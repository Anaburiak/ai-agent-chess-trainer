import json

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


def analyze_game(engine_path, game_path) -> list[dict]:
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    with open(game_path, "r", encoding="utf-8-sig") as f:
        game_data = json.load(f)
        try:
            for move in game_data["moves"]:
                board = chess.Board(move["fen_before"])
                # print(board)
                before = engine.analyse(board, chess.engine.Limit(time=0.1))
                board.push_uci(move["uci"])
                after = engine.analyse(board, chess.engine.Limit(time=0.1))
                player_color = chess.WHITE if move["color"] == "white" else chess.BLACK
                before_score = before["score"].pov(player_color).score()
                after_score = after["score"].pov(player_color).score()

                print(f"Color: {move['color']}")
                print(
                    f"Before Move: {move['uci']}, Score: {before_score}, Best Move: {before['pv'][0] if 'pv' in before else 'N/A'}"
                )
                print(
                    f"After Move: {move['uci']}, Score: {after_score}, Best Move: {after['pv'][0] if 'pv' in after else 'N/A'}"
                )
                # print(after, after['pv'][0].uci())
                if before_score is not None and after_score is not None:
                    cpl_score = max(0, before_score - after_score)
                    classification = classify_cpl(cpl_score)
                    # print(f"CPL: {cpl_score}, {classification}")
                else:
                    cpl_score = None
                    classification = "Требуется отдельная обработка"
                # print("CPL: невозможно вычислить обычным способом — обнаружена матовая оценка")
                best_move = before["pv"][0].uci() if "pv" in before else None
            return cpl_score, best_move, classification
        finally:
            engine.quit()


# Добавь в результат ply, move_number, san, fen_before и fen_after.

# Сохрани метаданные партии (metadata) в итоговый JSON.

# Вместо сохранения просто списка ходов сделай общий словарь с metadata и moves
