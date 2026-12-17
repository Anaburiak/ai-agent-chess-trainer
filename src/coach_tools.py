"""MCP tool registry scoped to one opened game, shared chess services underneath."""

from typing import Annotated, Literal, Protocol

import chess
from mcp.server import MCPServer
from pydantic import Field

from src.analyzer.move_effects import matching_moves, principal_reply
from src.analyzer.quality import decorated
from src.analyzer.stockfish import compare, profile
from src.analyzer.threats import square_pressure, tactical_context
from src.lyceum.review import turning_points
from src.mcp_server import Token, check_exercise_solution
from src.service import board_at, critical, variation

Ply = Annotated[int, Field(ge=0, le=400)]
Moves = Annotated[list[Token], Field(min_length=1, max_length=12)]


class MaterialSearch(Protocol):
    def search(self, query: str, limit: int) -> list[dict[str, str]]: ...


def move_summary(row):
    return {
        key: row.get(key)
        for key in (
            "ply",
            "move_number",
            "color",
            "san",
            "uci",
            "cpl",
            "quality_label",
            "classification",
            "player_before",
            "player_after",
            "best_move_san",
        )
    }


def compact_position(result):
    return {
        "terminal": result["terminal"],
        "depth": result.get("depth"),
        "lines": [
            {**line, "pv_san": line["pv_san"][:10], "pv_uci": line["pv_uci"][:10]}
            for line in result["lines"]
        ],
    }


def continuation_variant(ply, board, uci, san, analysis):
    line = next(iter(analysis["lines"]), None)
    replies = line["pv_uci"][:10] if line else []
    reply_labels = line["pv_san"][:4] if line else []
    # Keep the existing preview moves so chat can replay the branch from the game.
    prefix = board.move_stack[ply:]
    origin = board.copy(stack=len(prefix))
    for _ in prefix:
        origin.pop()
    replay = [move.uci() for move in prefix]
    replay.extend(uci)
    replay.extend(replies)
    return {
        "ply": ply,
        "fen": origin.fen(),
        "uci": replay[:64],
        "start_step": len(prefix) + 1,
        "label": " ".join([*san, *reply_labels]),
    }


def next_move_facts(board, line):
    if not line or not line["pv_uci"]:
        return None
    move = board.parse_uci(line["pv_uci"][0])
    capture = board.piece_at(move.to_square)
    return {
        "san": board.san(move),
        "from": chess.square_name(move.from_square),
        "to": chess.square_name(move.to_square),
        "captured_piece": "pawn"
        if board.is_en_passant(move)
        else chess.piece_name(capture.piece_type)
        if capture
        else None,
    }


def biggest_gain(rows, color):
    candidates = []
    for row in rows:
        if color != "either" and row["color"] != color:
            continue
        before, after = row["player_before"]["cp"], row["player_after"]["cp"]
        if before is not None and after is not None:
            candidates.append((after - before, row))
    best = max(candidates, key=lambda pair: pair[0], default=None)
    if best is None:
        return None
    gain_cp, row = best
    return {
        "ply": row["ply"],
        "move_number": row["move_number"],
        "color": row["color"],
        "san": row["san"],
        "gain_cp": gain_cp,
        "before_cp": row["player_before"]["cp"],
        "after_cp": row["player_after"]["cp"],
    }


def game_tools(
    library, game, mode, report, material_search=None, preview=None, current_ply=0
):
    server = MCPServer("Rok chess tools")
    settings = profile("quick", 2)

    if preview is not None:

        @server.tool(structured_output=True)
        def analyze_preview(moves: list[Token] | None = None) -> dict[str, object]:
            """Get Stockfish evidence for the preview currently on the board, optionally after extra SAN/UCI moves."""
            board = preview.copy()
            fen = board.fen()
            uci = variation(fen, moves)["uci"] if moves else []
            for token in uci:
                board.push_uci(token)
            return {
                "fen": fen,
                "uci": uci,
                **compact_position(library.inspect(board, settings)),
            }

    @server.tool(structured_output=True)
    def explain_move(
        move: Token | None = None,
        move_number: Annotated[int, Field(ge=1)] | None = None,
        color: Literal["white", "black"] | None = None,
        from_current_board: bool = False,
    ) -> dict[str, object]:
        """Resolve a played move by SAN/UCI or number and color, default to the selected move. Check concrete tactical effects. Set from_current_board for an unplayed candidate."""
        played_row = None
        if not from_current_board and (move or move_number is not None or color):
            matches = matching_moves(game["moves"], move, move_number, color)
            selected = game["moves"][current_ply - 1] if current_ply else None
            if selected in matches:
                played_row = selected
            elif len(matches) == 1:
                played_row = matches[0]
            elif matches:
                return {
                    "status": "ambiguous",
                    "matches": [
                        {key: row[key] for key in ("move_number", "color", "san")}
                        for row in matches[:5]
                    ],
                }
            elif move_number is not None or color:
                return {"status": "move_not_found"}
        elif (
            not from_current_board and move is None and preview is None and current_ply
        ):
            played_row = game["moves"][current_ply - 1]

        if played_row:
            board = board_at(game, played_row["ply"] - 1)
            played_move = board.parse_uci(played_row["uci"])
        else:
            board = (
                preview.copy() if preview is not None else board_at(game, current_ply)
            )
            if move:
                try:
                    played_move = board.parse_san(move)
                except ValueError:
                    return {"status": "move_not_found_or_illegal", "move": move}
            elif preview is not None and not from_current_board and board.move_stack:
                played_move = board.pop()
            else:
                return {"status": "move_needed"}
            if played_move not in board.legal_moves:
                return {"status": "move_not_found_or_illegal", "move": move}

        effects = tactical_context(board, played_move, detailed=True)
        effects["status"] = "ok"
        effects["move_number"] = board.fullmove_number
        board.push(played_move)
        try:
            if played_row and report:
                entry = report[played_row["ply"] - 1]
                analysis = entry["after"]
                effects["stockfish_alternatives"] = [
                    {
                        "san": choice["pv_san"][0],
                        "mover_score": choice[played_row["color"]],
                    }
                    for choice in entry["before"]["lines"]
                    if choice["pv_san"]
                ]
            else:
                analysis = library.inspect(board, settings)
            effects["stockfish_reply"] = principal_reply(
                board, analysis["lines"][0]["pv_uci"]
            )
        except RuntimeError:
            effects["stockfish_reply"] = None
        return effects

    @server.tool(structured_output=True)
    def inspect_square(
        ply: Ply, square: Annotated[str, Field(pattern="^[a-h][1-8]$")]
    ) -> dict[str, object]:
        """Get both sides' attackers/defenders, pins and legal captures on a square."""
        return square_pressure(board_at(game, ply), chess.parse_square(square))

    @server.tool(structured_output=True)
    def get_position(ply: Ply) -> dict[str, object]:
        """Get FEN and side to move after ply. Zero is the initial board."""
        board = board_at(game, ply)
        return {"fen": board.fen(), "turn": "white" if board.turn else "black"}

    @server.tool(structured_output=True)
    def get_game_moves(
        offset: Ply = 0, limit: Annotated[int, Field(ge=1, le=24)] = 12
    ) -> dict[str, object]:
        """Read a page of mainline moves. Offset is the number of skipped half-moves."""
        return {
            "moves": [
                move_summary(row)
                for row in (report or game["moves"])[offset : offset + limit]
            ]
        }

    @server.tool(structured_output=True)
    def analyze_move(ply: Annotated[int, Field(ge=1, le=400)]) -> dict[str, object]:
        """Get the played move with evaluations and alternatives before and after it."""
        board = board_at(game, ply)
        if report:
            row = report[ply - 1]
        else:
            after = library.inspect(board, settings)
            board.pop()
            move = game["moves"][ply - 1]
            row = decorated(
                {
                    **move,
                    **compare(library.inspect(board, settings), after, move["color"]),
                }
            )
        return {
            **move_summary(row),
            "before": compact_position(row["before"]),
            "after": compact_position(row["after"]),
        }

    @server.tool(structured_output=True)
    def get_best_moves(ply: Ply) -> dict[str, object]:
        """Get Stockfish candidate lines from the board after this ply."""
        board = board_at(game, ply)
        result = (
            (report[ply - 1]["after"] if ply else report[0]["before"])
            if report
            else library.inspect(board, settings)
        )
        position_analysis = compact_position(result)
        variants = [
            {
                "ply": ply,
                "fen": board.fen(),
                "uci": line["pv_uci"],
                "label": " ".join(line["pv_san"][:5]),
            }
            for line in position_analysis["lines"]
            if line["pv_uci"]
        ]
        return {
            "ply": ply,
            "side_to_move": "white" if board.turn else "black",
            "best_next_move": position_analysis["lines"][0]["pv_san"][0]
            if variants
            else None,
            "variants": variants,
            "first_move_facts": next_move_facts(
                board,
                position_analysis["lines"][0] if position_analysis["lines"] else None,
            ),
            **position_analysis,
        }

    def variation_board(ply):
        if ply is None and preview is not None:
            return preview.copy()
        return board_at(game, current_ply if ply is None else ply)

    @server.tool(structured_output=True)
    def validate_variation(moves: Moves, ply: Ply | None = None) -> dict[str, object]:
        """Check SAN or UCI legality. Omit ply to use the current board or preview."""
        board = variation_board(ply)
        return variation(board.fen(), moves)

    @server.tool(structured_output=True)
    def analyze_alternative(moves: Moves, ply: Ply | None = None) -> dict[str, object]:
        """Analyze an alternative and its Stockfish continuation. Omit ply for the current board. To replace a played move, use the ply before it."""
        board = variation_board(ply)
        start_ply = current_ply if ply is None else ply
        fen = board.fen()
        uci = variation(fen, moves)["uci"]
        reference = compact_position(library.inspect(board, settings))
        after = board.copy()
        san = [after.san_and_push(after.parse_uci(token)) for token in uci]
        continuation = compact_position(library.inspect(after, settings))
        variant = continuation_variant(start_ply, board, uci, san, continuation)
        last_proposed_step = variant["start_step"] + len(uci) - 1
        return {
            "ply": start_ply,
            "alternative_san": san,
            "fen_after_alternative": after.fen(),
            "before_alternative": reference,
            "after_alternative": continuation,
            "variants": [variant] if last_proposed_step <= len(variant["uci"]) else [],
        }

    def whole_game():
        # A long uncached game would exceed the chat's response budget.

        if report is None and len(game["moves"]) > 80:
            raise ValueError(
                "Для длинной партии сначала запусти анализ на панели Stockfish."
            )
        return (
            report
            if report is not None
            else [
                decorated(row)
                for row in library.report(
                    game, settings.model_copy(update={"depth": 8, "seconds": 0.1})
                )
            ]
        )

    @server.tool(structured_output=True)
    def get_biggest_gain(
        color: Literal["white", "black", "either"] = "either",
    ) -> dict[str, object]:
        """Find the played move with largest signed mover CP gain; excludes mate evaluations."""
        return {"move": biggest_gain(whole_game(), color)}

    if report:

        @server.tool(structured_output=True)
        def select_turning_points(
            color: Literal["white", "black"],
        ) -> dict[str, object]:
            """Select at most five mistakes made by the chosen side from saved Stockfish analysis."""
            return {"plies": turning_points(report, color)}

    @server.tool(structured_output=True)
    def analyze_game() -> dict[str, object]:
        """Get whole-game statistics and top critical moves."""
        rows = whole_game()
        moments = set(critical(rows))
        summary = {}
        for color in ("white", "black"):
            side = [row for row in rows if row["color"] == color]
            losses = [row["cpl"] for row in side if row["cpl"] is not None]
            top = sorted(
                (
                    row
                    for row in side
                    if row["ply"] in moments or row["quality"] == "miss"
                ),
                key=lambda row: (row["cpl"] is None, row["cpl"] or 0),
                reverse=True,
            )[:5]
            summary[color] = {
                "average_cpl": round(sum(losses) / len(losses), 1) if losses else None,
                "moves": len(side),
                "critical": [move_summary(row) for row in top],
            }
        return {"mode": mode if report else "quick", "statistics": summary}

    @server.tool(structured_output=True)
    def verify_exercise(ply: Ply, answer: Moves, expected: Moves) -> dict[str, object]:
        """Validate an exercise answer against an explicitly supplied answer line."""
        return check_exercise_solution(board_at(game, ply).fen(), answer, expected)

    if material_search is not None:

        @server.tool(structured_output=True)
        def search_material(
            query: Annotated[str, Field(min_length=1, max_length=250)],
        ) -> dict[str, object]:
            """Find sourced chess teaching material. Cite only returned sources."""
            return {"results": material_search.search(query, limit=3)[:3]}

    return server
