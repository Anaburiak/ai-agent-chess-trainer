"""Smoke test for the configured Stockfish binary."""

import chess
import pytest

from src.analyzer.stockfish import Settings, engine_binary, engine_session


def test_stockfish_returns_a_legal_move():
    try:
        engine_binary()
    except RuntimeError as error:
        pytest.skip(str(error))
    board = chess.Board()
    with engine_session(Settings()) as engine:
        result = engine.play(board, chess.engine.Limit(depth=2))
    assert result.move in board.legal_moves
