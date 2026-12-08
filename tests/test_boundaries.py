from unittest.mock import Mock

import chess
import chess.engine
import pytest

from src.analyzer.stockfish import Settings, engine_session, position
from src.parser.pgn_parser import (
    analyze_pgn,
    load_game_report,
    parse_pgn,
    validate_game_report,
)


@pytest.mark.parametrize(
    "error", [TimeoutError(), chess.engine.EngineTerminatedError("terminated")]
)
def test_engine_failure_cleanup(monkeypatch, error):
    engine = Mock()
    engine.analyse.side_effect = error
    monkeypatch.setattr("src.analyzer.stockfish.engine_binary", lambda path: "test")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda *a, **kw: engine)
    with (
        pytest.raises(RuntimeError, match="Stockfish"),
        engine_session(Settings()) as active,
    ):
        position(chess.Board(), active, Settings())
    engine.quit.assert_called_once()
    engine.close.assert_called_once()


def test_old_entry_point(tmp_path, monkeypatch):
    engine = Mock()
    engine.id = {"name": "Test engine"}
    engine.analyse.return_value = [
        {"score": chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE), "pv": []}
    ]
    monkeypatch.setattr("src.analyzer.stockfish.engine_binary", lambda path: "test")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda *a, **kw: engine)
    path = tmp_path / "game.pgn"
    path.write_text("1. e4 e5 *", encoding="utf-8")
    games = analyze_pgn(path, tmp_path)
    assert len(games) == 1 and games[0]["moves"][0]["best_move_uci"] is None
    assert validate_game_report(load_game_report(next(tmp_path.glob("*.json"))))
    assert not validate_game_report({})
    assert engine.analyse.call_count == 3


def test_limits_and_damaged_comments():
    with pytest.raises(ValueError):
        parse_pgn("1. e4 *\n\n" * 21)
    with pytest.raises(ValueError):
        parse_pgn("x" * 512001)
    assert parse_pgn("1. e4 { unfinished")["errors"]
    assert (
        parse_pgn('[FEN "invalid"]\n\n1. e4 *\n\n1. d4 *')["games"][0]["moves"][0][
            "san"
        ]
        == "d4"
    )
