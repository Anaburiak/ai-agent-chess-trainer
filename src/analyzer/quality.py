"""Transparent quality badges derived from engine output and verified book entries."""

import chess

LABELS = {
    "brilliant": "Блестящий ход",
    "great": "Отличный ход",
    "best": "Лучший ход",
    "excellent": "Превосходный ход",
    "good": "Хороший ход",
    "book": "Теоретический ход",
    "inaccuracy": "Неточность",
    "mistake": "Ошибка",
    "miss": "Упущенная возможность",
    "blunder": "Зевок",
}
VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}


def material(board, color):
    return sum(
        value * (len(board.pieces(piece, color)) - len(board.pieces(piece, not color)))
        for piece, value in VALUES.items()
    )


def sacrifice(row):
    """The main reply takes the offered piece and the deficit survives a short PV."""
    line = row["after"]["lines"][0]["pv_uci"]
    if len(line) < 3 or row["after"].get("depth", 0) < 15:
        return False
    before, board = chess.Board(row["fen_before"]), chess.Board(row["fen_after"])
    color = before.turn
    offered = chess.Move.from_uci(row["uci"]).to_square
    reply = chess.Move.from_uci(line[0])
    piece = board.piece_type_at(offered)
    if reply.to_square != offered or not piece or VALUES.get(piece, 0) < 3:
        return False
    baseline = material(before, color)
    for uci in line[:3]:
        board.push_uci(uci)
        if material(board, color) > baseline - 2:
            return False
    return True


def classify(row, book=None):
    if not row.get("before") or not row.get("after"):
        return None
    if book and (row["fen_before"], row["uci"]) in book:
        return "book"
    color = row["color"]
    first = row["player_before"]
    last = row["player_after"]
    cpl = row["cpl"]
    best = row["uci"] == row.get("best_move_uci")
    lines = row["before"]["lines"]
    second = lines[1][color] if len(lines) > 1 else {}
    second_cp = second.get("cp")
    if row["classification"] == "Пропущенный мат":
        return "miss"
    if row["classification"] == "Допущен мат":
        return "blunder"
    if cpl is None:
        return "best" if best or row["after"].get("terminal") == "CHECKMATE" else "good"
    if first["cp"] >= 175 and last["cp"] <= 50 and cpl >= 125:
        return "miss"
    if best and cpl <= 25:
        if (
            first["cp"] < 250
            and last["cp"] >= -25
            and row["before"].get("depth", 0) >= 15
            and sacrifice(row)
        ):
            return "brilliant"
        if (
            second_cp is not None
            and first["cp"] - second_cp >= 150
            and -100 <= first["cp"] <= 250
        ):
            return "great"
        return "best"
    if cpl <= 10:
        return "excellent"
    if cpl <= 20:
        return "good"
    if cpl <= 50:
        return "inaccuracy"
    return "mistake" if cpl <= 100 else "blunder"


def decorated(row, book=None):
    quality = classify(row, book)
    if not quality:
        return row
    result = {**row, "quality": quality, "quality_label": LABELS[quality]}
    if quality == "book":
        result["quality_source"] = book[row["fen_before"], row["uci"]]
    return result
