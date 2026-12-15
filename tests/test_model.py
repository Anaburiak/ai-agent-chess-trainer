import pytest
from pydantic import ValidationError

from src.models.game_metadata import GameMetaData
from src.models.game_report import GameReport
from src.models.move import Move
from src.parser.pgn_parser import parse_pgn


@pytest.fixture
def game():
    return parse_pgn("1. e4 e5 2. Nf3 *")["games"][0]


@pytest.fixture
def analyzed_move(game):
    return {
        **game["moves"][0],
        "cpl": 10,
        "classification": "Хороший ход",
        "best_move_uci": "e2e4",
        "best_move_san": "e4",
        "analysis_status": "success",
    }


def test_move(analyzed_move):
    assert Move.model_validate(analyzed_move).model_dump() == analyzed_move


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("color", "pink", "literal_error"),
        ("classification", "Good", "literal_error"),
        ("cpl", -1, "greater_than_equal"),
        ("unknown_field", "unknown", "extra_forbidden"),
    ],
)
def test_move_validation_rejects_invalid_fields(analyzed_move, field, value, error):
    with pytest.raises(ValidationError) as failure:
        Move.model_validate({**analyzed_move, field: value})
    assert failure.value.errors()[0]["loc"] == (field,)
    assert failure.value.errors()[0]["type"] == error


@pytest.mark.parametrize("required_field", ["cpl", "classification"])
def test_successful_analysis_requires_cpl_and_classification(
    analyzed_move, required_field
):
    analyzed_move.pop(required_field)
    with pytest.raises(ValidationError, match="requires classification and CPL"):
        Move.model_validate(analyzed_move)


def test_move_accepts_missing_cpl_before_analysis_and_for_mate_scores(game):
    fields = game["moves"][0]
    move = Move.model_validate(fields)
    assert move.cpl is None and move.analysis_status is None
    move = Move.model_validate(
        {
            **fields,
            "classification": "Форсированный мат",
            "analysis_status": "needs_manual",
        }
    )
    assert move.cpl is None and move.analysis_status == "needs_manual"


def test_metadata_accepts_missing_names_and_ratings():
    metadata = GameMetaData(result="1-0")
    assert metadata.white == metadata.black == "Unknown"
    assert metadata.white_elo is None and metadata.black_elo is None


def test_correct_game(game, tmp_path):
    report = GameReport(metadata=game["metadata"], moves=game["moves"])
    path = tmp_path / "report.json"
    path.write_text(report.model_dump_json(), encoding="utf-8")
    assert GameReport.model_validate_json(path.read_text(encoding="utf-8")) == report


@pytest.mark.parametrize("plies", [[], [1, 3], [1, 2, 2]])
def test_report_rejects_empty_or_nonconsecutive_moves(game, plies):
    moves = [{**move, "ply": ply} for move, ply in zip(game["moves"], plies)]
    error = "Ply must be consecutive" if plies else "at least 1 item"
    with pytest.raises(ValidationError, match=error):
        GameReport(metadata=game["metadata"], moves=moves)
