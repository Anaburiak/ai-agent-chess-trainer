import json
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.models.game_metadata import GameMetaData
from src.models.game_report import GameReport
from src.models.move import Move
import pytest
from pydantic import ValidationError
import uuid


def test_t():
    try:
        Move(
                ply=1,
                move_number=1,
                color="white",
                san="d4",
                uci="d2d4",
                fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                fen_after="rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
                analysis_status="success"
            )
    except ValidationError as e:
        print(e.errors())
        # assert e.errors()[0]['type'] == 'extra_forbidden'
        # assert e.errors()[0]['loc'] == ('unknown_field',)

def test_nonconsecutive_ply():
    with pytest.raises(ValidationError):
        GameReport(
            game_id="24ce38d7-c8e0-4933-a6a5-1d18ef259fd2",
            metadata=GameMetaData(
                white="Deep Fritz 10",
                black="Kramnik, V.",
                white_elo=None,
                black_elo=2750,
                result="1-0",
                eco="D10",
                source="Unknown Source",
                date="2006.11.27",
                event="Man vs Machine",
            ),
            moves=[
                Move(
                    ply=1,
                    move_number=1,
                    color="white",
                    san="d4",
                    uci="d2d4",
                    fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                    fen_after="rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
                    cpl=13,
                    classification="Хороший ход",
                    analysis_status="success",
                    best_move_uci="e2e4",
                    best_move_san="e4",
                ),
                Move(
                    ply=3,
                    move_number=1,
                    color="black",
                    san="d4",
                    uci="d2d4",
                    fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                    fen_after="rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
                    cpl=13,
                    classification="Хороший ход",
                    analysis_status="success",
                    best_move_uci="e2e4",
                    best_move_san="e4",
                ),
                Move(
                    ply=5,
                    move_number=2,
                    color="white",
                    san="d4",
                    uci="d2d4",
                    fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                    fen_after="rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
                    cpl=13,
                    classification="Хороший ход",
                    analysis_status="success",
                    best_move_uci="e2e4",
                    best_move_san="e4",
                ),
                Move(
                    ply=4,
                    move_number=2,
                    color="black",
                    san="d4",
                    uci="d2d4",
                    fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                    fen_after="rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
                    cpl=13,
                    classification="Хороший ход",
                    analysis_status="success",
                    best_move_uci="e2e4",
                    best_move_san="e4",
                )  
            ],
        )
        print(ValidationError.errors())