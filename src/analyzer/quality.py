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
    reply_line = row["after"]["lines"][0]["pv_uci"]
    if len(reply_line) < 3 or row["after"].get("depth", 0) < 15:
        return False
    initial_board, reply_board = (
        chess.Board(row["fen_before"]),
        chess.Board(row["fen_after"]),
    )
    color = initial_board.turn
    offered_square = chess.Move.from_uci(row["uci"]).to_square
    reply = chess.Move.from_uci(reply_line[0])
    offered_piece = reply_board.piece_type_at(offered_square)
    if (
        reply.to_square != offered_square
        or not offered_piece
        or VALUES.get(offered_piece, 0) < 3
    ):
        return False
    initial_material = material(initial_board, color)
    for uci in reply_line[:3]:
        reply_board.push_uci(uci)
        if material(reply_board, color) > initial_material - 2:
            return False
    return True


def classify(row, book=None):
    if not row.get("before") or not row.get("after"):
        return None
    if book and (row["fen_before"], row["uci"]) in book:
        return "book"
    color = row["color"]
    score_before = row["player_before"]
    score_after = row["player_after"]
    cpl = row["cpl"]
    matches_engine_choice = row["uci"] == row.get("best_move_uci")
    candidate_lines = row["before"]["lines"]
    runner_up = candidate_lines[1][color] if len(candidate_lines) > 1 else {}
    runner_up_cp = runner_up.get("cp")
    if row["classification"] == "Пропущенный мат":
        return "miss"
    if row["classification"] == "Допущен мат":
        return "blunder"
    if cpl is None:
        return (
            "best"
            if matches_engine_choice or row["after"].get("terminal") == "CHECKMATE"
            else "good"
        )
    if score_before["cp"] >= 175 and score_after["cp"] <= 50 and cpl >= 125:
        return "miss"
    if matches_engine_choice and cpl <= 25:
        if (
            score_before["cp"] < 250
            and score_after["cp"] >= -25
            and row["before"].get("depth", 0) >= 15
            and sacrifice(row)
        ):
            return "brilliant"
        if (
            runner_up_cp is not None
            and score_before["cp"] - runner_up_cp >= 150
            and -100 <= score_before["cp"] <= 250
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
