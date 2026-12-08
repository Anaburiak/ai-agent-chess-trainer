"""Launch from repository root with python -m src.mcp_server."""

from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from mcp.server import MCPServer
from pydantic import Field

from src.analyzer.stockfish import compare, profile
from src.service import Library, board_at, critical, parse_board, variation

server = MCPServer("AI Chess Trainer")
Mode = Literal["quick", "deep"]
Ply = Annotated[int, Field(ge=0, le=400)]
Token = Annotated[str, Field(min_length=1, max_length=12)]
Fen = Annotated[str, Field(min_length=8, max_length=120)]
GameId = UUID
library = lru_cache(maxsize=1)(Library)


@server.tool(structured_output=True)
def parse_pgn(
    text: Annotated[str, Field(min_length=1, max_length=512000)],
) -> dict[str, object]:
    """Import UTF-8 PGN as untrusted game data. Return IDs and per-game errors."""
    result = library().import_text(text)
    return {
        "games": [
            {
                "game_id": g["game_id"],
                "metadata": g["metadata"],
                "plies": len(g["moves"]),
            }
            for g in result["games"]
        ],
        "errors": result["errors"],
    }


@server.tool(structured_output=True)
def get_game_metadata(game_id: GameId) -> dict[str, object]:
    """Return original player names, result and optional source tags."""
    return library().get(game_id)["metadata"]


@server.tool(structured_output=True)
def get_game_moves(
    game_id: GameId, offset: Ply = 0, limit: Annotated[int, Field(ge=1, le=50)] = 20
) -> dict[str, object]:
    """Page through mainline moves with SAN, UCI and both positions."""
    return {"moves": library().get(game_id)["moves"][offset : offset + limit]}


@server.tool(structured_output=True)
def get_position(game_id: GameId, ply: Ply) -> dict[str, object]:
    """Return FEN after ply half-moves. Zero selects the starting position."""
    board = board_at(library().get(game_id), ply)
    return {"fen": board.fen(), "turn": "white" if board.turn else "black"}


@server.tool(structured_output=True)
def analyze_position(
    fen: Fen, mode: Mode = "quick", multipv: Annotated[int, Field(ge=1, le=3)] = 1
) -> dict[str, object]:
    """Get best moves, scores and principal variations for a standalone FEN."""
    return library().inspect(parse_board(fen), profile(mode, multipv))


@server.tool(structured_output=True)
def analyze_move(
    game_id: GameId, ply: Annotated[int, Field(ge=1, le=400)], mode: Mode = "quick"
) -> dict[str, object]:
    """Analyze the selected played move using the preceding game history."""
    game = library().get(game_id)
    board = board_at(game, ply)
    move = game["moves"][ply - 1]
    settings = profile(mode)
    after = library().inspect(board, settings)
    board.pop()
    return {**move, **compare(library().inspect(board, settings), after, move["color"])}


@server.tool(structured_output=True)
def analyze_game(game_id: GameId, mode: Mode = "quick") -> dict[str, object]:
    """Analyze and cache the game. Return a compact list of decisions and critical plies."""
    rows = library().report(library().get(game_id), profile(mode))
    return {
        "moves": [
            {
                k: row[k]
                for k in ("ply", "san", "cpl", "classification", "best_move_san")
            }
            for row in rows
        ],
        "critical": critical(rows),
    }


@server.tool(structured_output=True)
def validate_variation(
    fen: Fen, moves: Annotated[list[Token], Field(min_length=1, max_length=64)]
) -> dict[str, object]:
    """Validate one move or a sequence in SAN or UCI and return the final FEN."""
    return variation(fen, moves)


@server.tool(structured_output=True)
def check_exercise_solution(
    fen: Fen, answer: list[Token], expected: list[Token]
) -> dict[str, object]:
    """Compare two legal mainlines with the trainer's explicit answer key."""
    return {"correct": variation(fen, answer)["uci"] == variation(fen, expected)["uci"]}


if __name__ == "__main__":
    server.run(transport="stdio")
