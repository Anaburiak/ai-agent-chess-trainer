import asyncio

import chess

from src.analyzer.move_effects import move_effects
from src.chat_agent import move_evidence_for_chat
from src.coach_tools import game_tools
from src.parser.pgn_parser import parse_pgn


def test_move_escapes_rook_and_gives_check():
    board = chess.Board("4k3/8/8/8/3q4/8/8/3RK3 b - - 0 1")
    facts = move_effects(board, board.parse_san("Qh4+"))
    assert facts["escapes_capture"] == {
        "piece": {"piece": "queen", "square": "d4"},
        "to": "h4",
        "attackers": [{"piece": "rook", "square": "d1"}],
    }
    assert facts["gives_check"] and not facts["checkmate"]


def test_pin_and_center_are_specific():
    board = chess.Board("4k3/4n3/8/8/8/8/8/1R3K2 w - - 0 1")
    facts = move_effects(board, board.parse_san("Re1"))
    assert {"piece": "knight", "square": "e7"} in facts["newly_pinned_enemy_pieces"]
    assert not facts["gives_check"]
    initial = chess.Board()
    assert move_effects(initial, initial.parse_san("e4"))[
        "newly_controlled_center"
    ] == ["d5"]


def test_double_push_can_be_captured_en_passant():
    board = chess.Board("4k3/8/8/8/3p4/8/4P3/4K3 w - - 0 1")
    facts = move_effects(board, board.parse_san("e4"))
    assert facts["can_be_captured_by"] == [{"piece": "pawn", "square": "d4"}]
    board.push_san("e4")
    assert move_effects(board, board.parse_san("dxe3"))["captures"] == {
        "piece": "pawn",
        "square": "e4",
    }


class UnavailableEngine:
    def inspect(self, board, settings):
        raise RuntimeError("Stockfish недоступен")


def test_tool_resolves_named_move_elsewhere_in_open_game():
    game = parse_pgn("1. e4 e5 2. Nf3 Nc6 *")["games"][0]
    server = game_tools(UnavailableEngine(), game, "quick", None, current_ply=1)

    async def verify():
        result = await server.call_tool(
            "explain_move", {"move": "Nc6", "move_number": 2, "color": "black"}
        )
        facts = result.structured_content
        assert facts["status"] == "ok" and facts["moved_piece"]["square"] == "b8"
        assert facts["to"] == "c6" and facts["stockfish_reply"] is None
        selected = await server.call_tool("explain_move", {})
        assert selected.structured_content["san"] == "e4"

    asyncio.run(verify())


def test_tool_reports_ambiguity_and_accepts_explicit_candidate():
    game = parse_pgn("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 *")["games"][0]
    server = game_tools(UnavailableEngine(), game, "quick", None)

    async def verify():
        ambiguous = await server.call_tool("explain_move", {"move": "Nf3"})
        assert [
            row["move_number"] for row in ambiguous.structured_content["matches"]
        ] == [1, 3]
        candidate = await server.call_tool(
            "explain_move", {"move": "e4", "from_current_board": True}
        )
        assert candidate.structured_content["san"] == "e4"

    asyncio.run(verify())


def test_chat_preloads_named_move_from_open_game_and_selected_move():
    game = parse_pgn("1. e4 e5 2. Nf3 Nc6 *")["games"][0]
    board = chess.Board()
    position = move_evidence_for_chat(game, board, 0, None, "В чём идея 2…Nc6?")
    assert position["named_played_moves"][0]["moved_piece"]["square"] == "b8"
    aliases = move_evidence_for_chat(game, board, 0, None, "Зачем 2…Кс6?")
    assert aliases == position
    board.push_san("e4")
    selected = move_evidence_for_chat(game, board, 1, None, "Зачем этот ход?")
    assert selected["move_into_current_board"]["newly_controlled_center"] == ["d5"]
