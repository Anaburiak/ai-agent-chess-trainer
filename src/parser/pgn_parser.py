import json
import os
import sys
from pathlib import Path
from uuid import uuid4

# # Поднимаемся на 3 уровня вверх от текущего файла (parser -> src -> корень) и добавляем в пути
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import chess.pgn

from analyzer.stockfish import analyze_move

REPORTS_DIR = (
    Path(r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data")
    / "processed_games"
)
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

engine_path = r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\src\analyzer\stockfish-windows-x86-64-universal\stockfish\stockfish-windows-x86-64-universal.exe"
# game_path = r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\processed_games\game_report_0d1b6ee4-fb04-4b1c-a29e-bbbac053d78f.json"


def analyze_pgn(file_path, reports_dir=REPORTS_DIR) -> list[dict]:
    with open(file_path, encoding="utf-8-sig") as pgn:
        parsed_games = []
        while True:
            game = chess.pgn.read_game(pgn)
            if game is None:
                break
            if game.errors:
                print(f"Ошибки при чтении PGN: {game.errors}")
                continue
            board = game.board()
            if not board.is_valid():
                print("Invalid starting position")
                continue
            game_id = str(uuid4())
            parsed_pgn = {
                "game_id": game_id,
                "metadata": {
                    "white": game.headers.get("White", "N/A"),
                    "black": game.headers.get("Black", "N/A"),
                    "white_elo": game.headers.get("WhiteElo", None),
                    "black_elo": game.headers.get("BlackElo", None),
                    "result": game.headers.get("Result", "N/A"),
                    "eco": game.headers.get("ECO", None),
                    "date": game.headers.get("Date", "N/A"),
                    "source": game.headers.get("Source", "Unknown Source"),
                    "event": game.headers.get("Event", "Unknown Event"),
                },
                "moves": [],
            }
            for node in game.mainline():
                if node.move not in board.legal_moves:
                    raise ValueError(f"Illegal move: {node.move}")

                move_number = board.fullmove_number
                color = "white" if board.turn else "black"
                san = board.san(node.move)
                uci = node.move.uci()
                fen_before = board.fen()  # Получаем FEN до хода

                board.push(node.move)  # Делаем ход на доске

                fen_after = board.fen()  # Получаем FEN после хода

                cpl_score, best_move, classification = analyze_move(
                    engine_path, fen_before, fen_after, color
                )

                parsed_pgn["moves"].append(
                    {
                        "ply": node.ply(),
                        "move_number": move_number,
                        "color": color,
                        "san": san,
                        "uci": uci,
                        "fen_before": fen_before,
                        "fen_after": fen_after,
                        "cpl": cpl_score,
                        "classification": classification,
                        "best_move": best_move,
                    }
                )
            parsed_games.append(parsed_pgn)
            out = reports_dir / f"game_report_{game_id}.json"
            out.write_text(
                json.dumps(parsed_pgn, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"Отчёт: успешно создан {out}")
        if not parsed_games:
            print("В файле не найдено корректных партий.")
    return parsed_games


print(
    analyze_pgn(
        r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\b_Deep Fritz 10 - Kramnik,V (2750) [D10] Man vs Machine Bonn, Germany (2), 27.11.2006.pgn"
    )
)
# print(
#     analyze_pgn(
#         r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\n_burlon vs ssingh 2026.pgn"
#     )
# )
# print(
#     analyze_pgn(
#         r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\lichess_study_botvinnik-v-tal-1960-world-championship-match_by_rowrulz_2021.11.29.pgn"
#     )
# )
