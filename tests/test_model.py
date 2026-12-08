import json

from src.models.game_metadata import GameMetaData
from src.models.game_report import GameReport
from src.models.move import Move
import pytest
from pydantic import ValidationError
import uuid
from pathlib import Path
import random

BASE_DIR = Path(__file__).resolve().parents[1]
GAMES_DIR = BASE_DIR / "data" / "processed_games"
game_files = list(GAMES_DIR.glob("*.json")) 
if not game_files:
    raise FileNotFoundError(f"В папке {GAMES_DIR} нет файлов для теста!")
GAME_REPORT = random.choice(game_files)

example_model = GameReport(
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
        )
    ],
)

first_metadata = GameMetaData(
    white="Mikhail Tal",
    black="Mikhail Botvinnik",
    white_elo=None,
    black_elo=None,
    result="1/2-1/2",
    eco="B11",
    source="Unknown Source",
    date="1960.03.19",
    event="Botvinnik - Tal World Championship Match",
)
first_move = Move(
    ply=1,
    move_number=1,
    color="white",
    san="e4",
    uci="e2e4",
    fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    cpl=10,
    classification="Хороший ход",
    analysis_status="success",
    best_move_uci="e4c8",
    best_move_san="Nc8",
)


def test_move():
    move_dict = {
        "ply": 1,
        "move_number": 1,
        "color": "white",
        "san": "e4",
        "uci": "e2e4",
        "fen_before": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "fen_after": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
        "cpl": 10,
        "classification": "Хороший ход",
        "analysis_status": "success",
        "best_move_uci": "e4c8",
        "best_move_san": "Nc8",
    }
    move = Move(**move_dict)
    assert move.model_dump() == move_dict


def test_correct_game(game=GAME_REPORT):
    with open(game, "r", encoding="utf-8") as f:
        game = json.load(f)
        GameReport.model_validate(game)

def test_uuid(model=example_model):
    assert isinstance(model.game_id, uuid.UUID)

def test_move_with_invalid_color():
    # менеджер контекста pytest.raises, 
    # чтобы перехватить ожидаемую ошибку
    with pytest.raises(ValidationError):
        # код, который ДОЛЖЕН упасть
        Move(
            ply=1,
            move_number=1,
            color="pink",
            san="e4",
            uci="e2e4",
            fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            cpl=10,
            classification="Хороший ход",
            analysis_status="success",
            best_move_uci="e4c8",
            best_move_san="Nc8",  
        )
        assert ValidationError.errors()[0]['type'] == 'literal_error'
        assert ValidationError.errors()[0]['loc'] == ('color',)

def test_move_with_invalid_classification():
    with pytest.raises(ValidationError):
        Move(
            ply=1,
            move_number=1,
            color="white",
            san="e4",
            uci="e2e4",
            fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            cpl=10,
            classification="Good one",
            analysis_status="success",
            best_move_uci="e4c8",
            best_move_san="Nc8",  
        )
        assert ValidationError.errors()[0]['type'] == 'literal_error'
        assert ValidationError.errors()[0]['loc'] == ('classification',)
        #assert "Input should be 'Хороший ход', 'Неточность', 'Ошибка', 'Зевок', 'Неизвестно' or None" in str(exc_info.value)

def test_move_with_negative_cpl():
    with pytest.raises(ValidationError):
        Move(
            ply=1,
            move_number=1,
            color="white",
            san="e4",
            uci="e2e4",
            fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            cpl=-10,
            classification="Хороший ход",
            analysis_status="success",
            best_move_uci="e4c8",
            best_move_san="Nc8",  
        )
        assert ValidationError.errors()[0]['type'] == 'greater_than_equal'
        assert ValidationError.errors()[0]['loc'] == ('cpl',)

def test_move_with_no_cpl():
    move = Move(
            ply=1,
            move_number=1,
            color="white",
            san="e4",
            uci="e2e4",
            fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            cpl=None,
            classification="Хороший ход",
            analysis_status="success",
            best_move_uci="e4c8",
            best_move_san="Nc8",  
        )
    assert move.cpl is None

def test_move_with_no_elo():
    GameMetaData(
                white="Mikhail Tal",
                black="Mikhail Botvinnik",
                result="1/2-1/2",
                source="Unknown Source",
                date="1960.03.19",
                event="Botvinnik - Tal World Championship Match" 
    )

def test_empty_moveslist():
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
            moves=[]
        )
        assert ValidationError.errors()[0]['type'] == 'too_short'
        assert ValidationError.errors()[0]['loc'] == ('moves',)

def test_consecutive_ply():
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
                ply=2,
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
                ply=3,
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
        assert ValidationError.errors()[0]['type'] == 'value_error'
        assert ValidationError.errors()[0]['msg'] == 'Value error, Ply must be consecutive' 

def test_duplicate_ply():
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
                    ply=2,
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
                    ply=3,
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
                    ply=3,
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
        assert ValidationError.errors()[0]['type'] == 'value_error'
        assert ValidationError.errors()[0]['msg'] == 'Value error, Ply must be consecutive' 

def test_parser_integration():
    with open(GAME_REPORT, 'r', encoding='utf-8') as f:
        game_report = json.load(f)
        model_report = GameReport(**game_report)
    assert model_report.model_validate(game_report)
    assert model_report.model_dump(mode='json') == game_report


def test_unknown_field():
    with pytest.raises(ValidationError):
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
            unknown_field="unknown_field",
        )
        assert ValidationError.errors()[0]['type'] == 'extra_forbidden'
        assert ValidationError.errors()[0]['loc'] == ('unknown_field',)

def test_abscence_of_unnecessary_field():
    Move(
            ply=1,
            move_number=1,
            color="white",
            san="d4",
            uci="d2d4",
            fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            fen_after="rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
            analysis_status="needs_manual"
        )
    GameMetaData(
                result="1-0"
            )
    
def test_analysis_status_without_necessary_fields():
    with pytest.raises(ValidationError):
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
        assert ValidationError.errors()[0]['type'] == "value_error"
        assert ValidationError.errors()[0]['msg'] == "Successful analysis although obligatory field is not filled"