import json
from pathlib import Path
from uuid import uuid4

import chess.pgn

REPORTS_DIR = (
    Path(r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data")
    / "processed_games"
)
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def analyze_pgn(file_path) -> list[dict]:
    with open(file_path, encoding="utf-8-sig") as pgn:
        parsed_games = []
        # game = chess.pgn.read_game(pgn)
        # print(game)
        # folder_id = str(uuid4())
        # game_name = f"game_report_{folder_id}"
        # current_report_folder = REPORTS_DIR / game_name
        # current_report_folder.mkdir(parents=True, exist_ok=True)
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
            # with open(current_report_folder / f"{game_name}.json", 'a', encoding="utf-8-sig") as f:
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

                parsed_pgn["moves"].append(
                    {
                        "ply": node.ply(),
                        "move_number": move_number,  # (node.ply() + 1) // 2,
                        "color": color,
                        "san": san,
                        "uci": uci,
                        "fen_before": fen_before,
                        "fen_after": fen_after,
                    }
                )
            parsed_games.append(parsed_pgn)
            # pgn_name = out.stem
            # new_file_path = current_report_folder / filename
            out = REPORTS_DIR / f"game_report_{game_id}.json"
            out.write_text(json.dumps(parsed_pgn, ensure_ascii=False, indent=2))
            # out.write_text(json.dumps(parsed_games, ensure_ascii=False, indent=2) + '\n')
            print(f"Отчёт: успешно создан {out}")  # в папке {current_report_folder}")

        if not parsed_games:
            print("В файле не найдено корректных партий.")
    return parsed_games


print(
    analyze_pgn(
        r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\b_Deep Fritz 10 - Kramnik,V (2750) [D10] Man vs Machine Bonn, Germany (2), 27.11.2006.pgn"
    )
)
print(
    analyze_pgn(
        r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\n_burlon vs ssingh 2026.pgn"
    )
)
print(
    analyze_pgn(
        r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\lichess_study_botvinnik-v-tal-1960-world-championship-match_by_rowrulz_2021.11.29.pgn"
    )
)
# print(analyze_pgn(r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\new.pgn"))
# out.write_text(json.dumps(analize_pgn(r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\chess-games\b_Deep Fritz 10 - Kramnik,V (2750) [D10] Man vs Machine Bonn, Germany (2), 27.11.2006.pgn"), ensure_ascii=False, indent=2), encoding="utf-8")
# print(f"Итого: документов {counter.doc_calls}, запросов {counter.query_calls}")
