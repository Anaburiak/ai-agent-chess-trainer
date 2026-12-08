import chess
import pytest

from src.analyzer.quality import classify


def record(before=40, after=40, *, best=False, second=None):
    return {
        "before": {"lines": [{}, {"white": {"cp": second}}]},
        "after": {"lines": [{}]},
        "color": "white",
        "player_before": {"cp": before},
        "player_after": {"cp": after},
        "classification": "Хороший ход",
        "cpl": max(0, before - after),
        "uci": "e2e4",
        "best_move_uci": "e2e4" if best else "d2d4",
        "fen_before": chess.STARTING_FEN,
    }


@pytest.mark.parametrize(
    "before,after,best,second,expected",
    [
        (40, 40, True, 20, "best"),
        (40, 40, True, -120, "great"),
        (40, 38, False, 20, "excellent"),
        (40, 24, False, 20, "good"),
        (40, 0, False, 20, "inaccuracy"),
        (40, -40, False, 20, "mistake"),
        (40, -110, False, 20, "blunder"),
        (200, 20, False, 20, "miss"),
    ],
)
def test_numeric_badges(before, after, best, second, expected):
    assert classify(record(before, after, best=best, second=second)) == expected


@pytest.mark.parametrize(
    "label,result",
    [
        ("Пропущенный мат", "miss"),
        ("Допущен мат", "blunder"),
        ("Форсированный мат", "best"),
    ],
)
def test_mate_badges(label, result):
    row = record(best=True)
    row.update(cpl=None, classification=label)
    assert classify(row) == result


def test_book_requires_source():
    row = record()
    assert classify(row) != "book"
    assert classify(row, {(chess.STARTING_FEN, "e2e4"): "verified source"}) == "book"


def test_brilliant_requires_sacrificed_piece_and_confirmed_depth():
    board = chess.Board(
        "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 5"
    )
    start = board.fen()
    move = board.push_san("Bxf7+")
    pv = [board.copy().parse_san("Kxf7").uci()]
    end = board.fen()
    board.push_uci(pv[0])
    for san in ("Nc3", "d6"):
        pv.append(board.push_san(san).uci())
    row = record(best=True)
    row.update(
        uci=move.uci(), best_move_uci=move.uci(), fen_before=start, fen_after=end
    )
    row["before"]["depth"] = 16
    row["after"] = {"depth": 16, "lines": [{"pv_uci": pv}]}
    assert classify(row) == "brilliant"
    row["after"]["depth"] = 10
    assert classify(row) == "best"
