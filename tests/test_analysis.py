from pathlib import Path

import chess
import chess.engine
import pytest

from src.analyzer.stockfish import (
    Settings,
    classify_cpl,
    compare,
    engine_session,
    line_data,
    position,
    profile,
)
from src.parser.pgn_parser import parse_file, parse_pgn


@pytest.mark.parametrize(
    "pgn,last",
    [
        ("1. e4 a6 2. e5 d5 3. exd6 *", "e5d6"),
        ("1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. O-O *", "e1g1"),
        ("1. f3 e5 2. g4 Qh4# 0-1", "d8h4"),
        ('[SetUp "1"]\n[FEN "7k/P7/8/8/8/8/8/K7 w - - 0 42"]\n\n42. a8=Q+ *', "a7a8q"),
        ('[FEN "7k/8/8/8/8/8/8/K7 b - - 0 42"]\n\n42... Kg8 *', "h8g8"),
    ],
)
def test_replay(pgn, last):
    game = parse_pgn(pgn)["games"][0]
    board = chess.Board(game["initial_fen"])
    for ply, row in enumerate(game["moves"], 1):
        assert (ply, board.fen(), board.fullmove_number, board.turn) == (
            row["ply"],
            row["fen_before"],
            row["move_number"],
            row["color"] == "white",
        )
        assert board.push_san(row["san"]).uci() == row["uci"]
        assert board.fen() == row["fen_after"]
    assert row["uci"] == last


def test_isolated_games():
    parsed = parse_pgn(
        '[WhiteElo "?"]\n[ECO "D97"]\n\n1. e4 *\n\n1. e4 e5 2. Bh6 *\n\n1. d4 *'
    )
    assert len(parsed["games"]) == 2
    assert parsed["errors"][0]["game"] == 2
    metadata = parsed["games"][0]["metadata"]
    assert metadata["eco"] == "D97" and metadata["white_elo"] is None
    assert parse_pgn("1. e4 garbage *")["errors"]


@pytest.mark.parametrize(
    "cp,label",
    [
        (0, "Хороший ход"),
        (20, "Хороший ход"),
        (21, "Неточность"),
        (50, "Неточность"),
        (51, "Ошибка"),
        (100, "Ошибка"),
        (101, "Зевок"),
    ],
)
def test_threshold(cp, label):
    assert classify_cpl(cp) == label


def snapshot(score):
    return {
        "lines": [
            line_data(chess.Board(), chess.engine.PovScore(score, chess.WHITE), [])
        ]
    }


def test_perspective_and_mate():
    cp, mate = chess.engine.Cp, chess.engine.Mate
    for color, sign in [("white", 1), ("black", -1)]:
        row = compare(snapshot(cp(60 * sign)), snapshot(cp(-10 * sign)), color)
        assert row["cpl"] == 70 and row["best_move_san"] is None
        assert row["analysis_status"] == "success"
        row = compare(snapshot(mate(2 * sign)), snapshot(cp(80 * sign)), color)
        assert row["cpl"] is None and row["classification"] == "Пропущенный мат"
        assert row["analysis_status"] == "needs_manual"
        assert (
            compare(snapshot(cp(0)), snapshot(mate(-2 * sign)), color)["classification"]
            == "Допущен мат"
        )


def test_escape_from_losing_mate():
    result = compare(
        snapshot(chess.engine.Mate(-2)), snapshot(chess.engine.Cp(-50)), "white"
    )
    assert result["classification"] == "Уход от мата" and result["cpl"] is None


def test_invalid_config(monkeypatch):
    monkeypatch.setenv("STOCKFISH_THREADS", "100")
    with pytest.raises(ValueError):
        profile()
    with (
        pytest.raises(RuntimeError),
        engine_session(Settings(), "nonexistent-engine-xyz"),
    ):
        pass


def test_real_engine():
    from src.analyzer.stockfish import engine_binary

    try:
        engine_binary()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    with engine_session(Settings()) as engine:
        board = chess.Board()
        result = position(board, engine, Settings(multipv=2))
        assert len(result["lines"]) == 2
        for line in result["lines"]:
            copy = board.copy()
            for uci, san in zip(line["pv_uci"], line["pv_san"], strict=True):
                assert copy.push_san(san).uci() == uci
        stalemate = position(
            chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), engine, Settings()
        )
        assert (
            stalemate["terminal"] == "STALEMATE"
            and stalemate["lines"][0]["white"]["cp"] == 0
        )


def test_demo_source():
    result = parse_file(
        Path("data/raw_games/g_byrne-fischer-1956-game-of-the-century.pgn")
    )
    assert not result["errors"] and len(result["games"][0]["moves"]) == 82
