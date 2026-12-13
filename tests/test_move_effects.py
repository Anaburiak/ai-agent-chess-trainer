import asyncio

import chess

from src.analyzer.move_effects import move_effects
from src.chat_agent import move_evidence_for_chat
from src.chess_answers import brilliant_answer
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


def test_chat_exposes_verified_brilliant_move_captures_for_both_references():
    initial = "6r1/1p1nkp2/2p3b1/4r1pN/8/1B5N/P1P2PP1/3R1K2 w - - 0 27"
    game = parse_pgn(f'[FEN "{initial}"]\n\n27. Rxd7+ *')["games"][0]
    continuation = ["e7d7", "h5f6", "d7d6", "f6g8", "e5c5"]
    report = [
        {
            **game["moves"][0],
            "quality": "brilliant",
            "quality_label": "Блестящий ход",
            "best_move_san": "Rxd7+",
            "player_before": {"cp": 2},
            "player_after": {"cp": 5},
            "before": {"lines": []},
            "after": {"lines": [{"pv_uci": continuation}]},
        },
    ]
    board = chess.Board(initial)
    board.push_san("Rxd7+")
    selected = move_evidence_for_chat(game, board, 1, report, "Почему это бриллиант?")
    named = move_evidence_for_chat(game, board, 1, report, "Почему 27 ход блестящий?")

    evidence = selected["move_into_current_board"]["brilliant_evidence"]
    assert named["named_played_moves"][0]["brilliant_evidence"] == evidence
    assert evidence["first_choice_before_move"] == "Rxd7+"
    assert evidence["mover_score_after_cp"] == 5
    assert evidence["verified_line"][:4] == [
        {"san": "Kxd7", "captures": "rook"},
        {"san": "Nf6+", "captures": None},
        {"san": "Kd6", "captures": None},
        {"san": "Nxg8", "captures": "rook"},
    ]
    answer = brilliant_answer(game, report[0], "deep")
    assert "Kxd7" in answer and "Nxg8" in answer
    assert answer.startswith("Если чёрные возьмут ладью")
    assert "вилка, конь даёт шах и атакует ладью на g8" in answer
    assert answer.index("вилка") < answer.index("Линия Stockfish")
    assert "+5 cp" in answer
    quick = {**report[0], "quality": "great", "quality_label": "Отличный ход"}
    assert "«Отличный ход»" in brilliant_answer(game, quick, "quick")


def test_byrne_fischer_qb4_answers_rook_threat_opened_by_axb6():
    from src.analyzer.threats import tactical_context
    from src.parser.pgn_parser import parse_file
    from src.service import DEMO, board_at

    game = parse_file(DEMO)["games"][0]
    board = board_at(game, 46)
    facts = tactical_context(board, board.parse_san("Qb4"), detailed=True)
    assert facts["previous_move"]["san"] == "axb6"
    assert facts["answers_new_threats"][0] == {
        "attacker": {"piece": "rook", "square": "a8"},
        "target": {"piece": "queen", "square": "a3"},
        "capture_san": "Rxa3",
        "legal_recaptures": [],
        "opened_by_vacating": "a7",
    }
    assert facts["escapes_capture"]["to"] == "b4"
    assert all(
        term in facts["verified_threat_chain"] for term in ("axb6", "a7", "Rxa3", "b4")
    )
    assert facts["can_be_captured_by"] == [] and not facts["only_legal_move"]
    assert any(
        hit["capture_san"] == "Nxd1" for hit in facts["remaining_enemy_captures"]
    )
    position = move_evidence_for_chat(
        game, board_at(game, 0), 0, None, "24 ход белых зачем был сделан?"
    )
    assert position["named_played_moves"][0]["ply"] == 47


def test_reinforcement_and_countercheck_are_distinct():
    from src.analyzer.threats import tactical_context

    board = chess.Board("3rk3/8/8/8/3Q4/8/8/R3K3 w - - 0 1")
    facts = tactical_context(board, board.parse_san("Rd1"))
    assert {"piece": "queen", "square": "d4"} in facts["newly_defended"]
    assert facts["remaining_enemy_captures"][0]["legal_recaptures"] == ["Rxd4"]
    board = chess.Board("3rk3/8/8/8/2BQ4/8/8/4K3 w - - 0 1")
    facts = tactical_context(board, board.parse_san("Bb5+"))
    assert facts["gives_check"]
    assert facts["other_resolved_captures"][0]["capture_san"] == "Rxd4"
    assert not facts["escapes_capture"]


def test_fork_mate_prevention_and_forced_response():
    from src.analyzer.threats import tactical_context

    board = chess.Board("q3k3/8/8/1N6/8/8/7K/8 w - - 0 1")
    facts = tactical_context(board, board.parse_san("Nc7+"))
    assert {target["square"] for target in facts["fork_targets"]} == {"a8", "e8"}

    board = chess.Board()
    for san in ("f3", "e5", "g4", "Nc6"):
        board.push_san(san)
    assert (
        "Qh4#" in tactical_context(board, board.parse_san("h4"))["prevents_mate_in_one"]
    )
    forced = chess.Board("7k/8/5K2/8/8/8/7R/8 b - - 0 1")
    assert tactical_context(forced, forced.parse_san("Kg8"))["only_legal_move"]
