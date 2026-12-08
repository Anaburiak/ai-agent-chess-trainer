import chess
import chess.engine


def classify_cpl(cpl_score: int | None) -> str:
    category = (
        "Хороший ход"
        if cpl_score <= 20
        else "Неточность"
        if 21 <= cpl_score <= 50
        else "Ошибка"
        if 51 <= cpl_score <= 100
        else "Зевок"
        if cpl_score > 100 or cpl_score is None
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

    if before_score is not None and after_score is not None:
        cpl_score = max(0, before_score - after_score)
        try:
            classification = classify_cpl(cpl_score)
            analysis_status = "success"
        except Exception as e:
            analysis_status = "error"
            error = str(e)
    else:
        cpl_score = None
        classification = None
        analysis_status = "needs_manual"
    pv = before.get("pv")
    best_move_uci = pv[0].uci()
    board_before = chess.Board(fen_before)
    if best_move_uci is not None:
        best_move_san = board_before.san(chess.Move.from_uci(best_move_uci))
    else:
        best_move_san = None
    best_move_san = board_before.san(chess.Move.from_uci(best_move_uci))
    return cpl_score, best_move_uci, str(best_move_san), classification, analysis_status


