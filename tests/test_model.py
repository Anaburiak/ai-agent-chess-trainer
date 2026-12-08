from src.models.game_metadata import GameMetaData
from src.models.game_report import Example
from src.models.move import Move


example_model = Example(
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
    best_move_uci="e4c8",
    best_move_san="Nc8",
)


def test_move():
    move = Move(
        ply=1,
        move_number=1,
        color="white",
        san="e4",
        uci="e2e4",
        fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
        cpl=10,
        classification="Хороший ход",
        best_move_uci="e4c8",
        best_move_san="Nc8",
    )
    assert move.model_dump() == {
        "ply": 1,
        "move_number": 1,
        "color": "white",
        "san": "e4",
        "uci": "e2e4",
        "fen_before": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "fen_after": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
        "cpl": 10,
        "classification": "Хороший ход",
        "best_move_uci": "e4c8",
        "best_move_san": "Nc8",
    }


def test_correct_game(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(example_model.model_dump_json(), encoding="utf-8")
    assert (
        Example.model_validate_json(path.read_text(encoding="utf-8")) == example_model
    )
