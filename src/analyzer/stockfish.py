import chess
import chess.engine


def classify_cpl(cpl_score: int) -> str:
    category = (
        "Хороший ход"
        if cpl_score <= 20
        else "Неточность"
        if 21 <= cpl_score <= 50
        else "Ошибка"
        if 51 <= cpl_score <= 100
        else "Зевок"
        if cpl_score > 100
        else "Неизвестно"
    )
    return category


def analyze_move(
    fen_before, fen_after, color, engine
) -> tuple[int | None, str | None, str | None, str]:
    board = chess.Board(fen_before)
    # print(board)
    before = engine.analyse(board, chess.engine.Limit(depth=12))
    board = chess.Board(fen_after)
    after = engine.analyse(board, chess.engine.Limit(depth=12))
    player_color = chess.WHITE if color == "white" else chess.BLACK

    before_score = before["score"].pov(player_color).score()
    after_score = after["score"].pov(player_color).score()

    # print(f"Color: {color}")
    # print(f"Score: {before_score}, Best Move: {before['pv'][0] if 'pv' in before else 'N/A'}")
    # print(f"Score: {after_score}, Best Move: {after['pv'][0] if 'pv' in after else 'N/A'}")
    # print(after, after['pv'][0].uci())
    if before_score is not None and after_score is not None:
        cpl_score = max(0, before_score - after_score)
        classification = classify_cpl(cpl_score)
        # print(f"CPL: {cpl_score}, {classification}")
    else:
        cpl_score = None
        classification = "Требуется отдельная обработка"
        # print("CPL: невозможно вычислить обычным способом — обнаружена матовая оценка")
    pv = before.get("pv")
    best_move_uci = pv[0].uci()
    board_before = chess.Board(fen_before)
    if best_move_uci is not None:
        best_move_san = board_before.san(chess.Move.from_uci(best_move_uci))
    else:
        best_move_san = None
    best_move_san = board_before.san(chess.Move.from_uci(best_move_uci))
    return cpl_score, best_move_uci, str(best_move_san), classification
