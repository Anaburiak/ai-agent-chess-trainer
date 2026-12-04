import json
from pathlib import Path
from uuid import uuid4

import chess
import chess.engine

REPORTS_DIR = (
    Path(r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data")
    / "analyzed_games"
)
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

engine_path = r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\src\analyzer\stockfish-windows-x86-64-universal\stockfish\stockfish-windows-x86-64-universal.exe"
game_path = r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\processed_games\game_report_0d1b6ee4-fb04-4b1c-a29e-bbbac053d78f.json"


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


def analyze_game(engine_path, game_path, reports_dir=REPORTS_DIR) -> list[dict]:
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    with open(game_path, "r", encoding="utf-8-sig") as f:
        game_data = json.load(f)
        move_analyzes = []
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
                    print(f"CPL: {cpl_score}, {classification}")
                else:
                    cpl_score = None
                    classification = "Требуется отдельная обработка"
                # print("CPL: невозможно вычислить обычным способом — обнаружена матовая оценка")
                move_analyze = {
                    "move": move["uci"],
                    "color": move["color"],
                    "cpl": cpl_score,
                    "classification": classification,
                    "best_move": after["pv"][0].uci() if "pv" in after else None,
                }
                move_analyzes.append(move_analyze)
            analyze_id = str(uuid4())
            out = reports_dir / f"game_analyze_{analyze_id}.json"
            out.write_text(
                json.dumps(move_analyzes, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return move_analyzes
        finally:
            engine.quit()


analyze_game(engine_path, game_path)
