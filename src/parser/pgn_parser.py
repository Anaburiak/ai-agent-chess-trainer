import json
from pathlib import Path
from uuid import uuid4

import chess.engine
import chess.pgn

BASE_DIR = Path(__file__).resolve().parents[2]

from analyzer.stockfish import analyze_move

REPORTS_DIR = BASE_DIR / "data" / "processed_games"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
ENGINE_PATH = (
    BASE_DIR
    / "analyzer"
    / "stockfish-windows-x86-64-universal"
    / "stockfish"
    / "stockfish-windows-x86-64-universal.exe"
)


def load_game_report(file) -> dict:
    with open(file, "r", encoding="utf-8") as f:
        game_report = json.load(f)
        result = {
            "game_id": game_report["game_id"],
            "metadata": game_report["metadata"],
            "white": game_report["metadata"].get("white"),
            "black": game_report["metadata"].get("black"),
            "result": game_report["metadata"].get("result"),
            "moves_list": game_report["moves"],
        }
        return result


def validate_game_report(load_game_result: dict) -> bool:
    game_id_exist = (
        bool(load_game_result.get("game_id"))
        if isinstance(load_game_result.get("game_id"), str)
        else False
    )
    metadata_exist = (
        bool(load_game_result.get("metadata"))
        if isinstance(load_game_result.get("metadata"), dict)
        else False
    )
    white_exist = (
        bool(load_game_result.get("white"))
        if isinstance(load_game_result.get("white"), str)
        else False
    )
    black_exist = (
        bool(load_game_result.get("black"))
        if isinstance(load_game_result.get("black"), str)
        else False
    )
    result_exist = (
        bool(load_game_result.get("result"))
        if isinstance(load_game_result.get("result"), str)
        else False
    )
    moves_is_list = (
        bool(load_game_result.get("moves_list"))
        if isinstance(load_game_result.get("moves_list"), list)
        else False
    )
    fen_before_exist = all(
        [
            True
            if move.get("fen_before") and move.get("fen_before") is not None
            else False
            for move in load_game_result["moves_list"]
        ]
    )
    fen_after_exist = all(
        [
            True
            if move.get("fen_after") and move.get("fen_after") is not None
            else False
            for move in load_game_result["moves_list"]
        ]
    )
    san_exists = all(
        [
            True if move.get("san") and move.get("san") is not None else False
            for move in load_game_result.get("moves_list")
        ]
    )
    uci_exists = all(
        [
            True if move.get("uci") and move.get("uci") is not None else False
            for move in load_game_result.get("moves_list")
        ]
    )
    ply_exists = all(
        [
            True if move.get("ply") == i else False
            for i, move in enumerate(load_game_result.get("moves_list"), start=1)
        ]
    )
    # последовательность нарушена
    return all(
        [
            game_id_exist,
            metadata_exist,
            white_exist,
            black_exist,
            result_exist,
            moves_is_list,
            fen_before_exist,
            fen_after_exist,
            san_exists,
            uci_exists,
            ply_exists,
        ]
    )


def analyze_pgn(
    file_path, reports_dir=REPORTS_DIR, engine_path=ENGINE_PATH
) -> list[dict]:
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    try:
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
                        "white": game.headers.get("White", None),
                        "black": game.headers.get("Black", None),
                        "white_elo": int(game.headers.get("WhiteElo"))
                        if game.headers.get("WhiteElo") is not None
                        else None,
                        "black_elo": int(game.headers.get("BlackElo"))
                        if game.headers.get("BlackElo") is not None
                        else None,
                        "result": game.headers.get("Result", None),
                        "eco": game.headers.get("ECO", None),
                        "date": game.headers.get("Date", None),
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

                    (
                        cpl_score,
                        best_move_uci,
                        best_move_san,
                        classification,
                        analysis_status,
                    ) = analyze_move(fen_before, fen_after, color, engine)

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
                            "analysis_status": analysis_status,
                            "best_move_uci": best_move_uci,
                            "best_move_san": best_move_san,
                        }
                    )
                parsed_games.append(parsed_pgn)
                out = reports_dir / f"game_report_{game_id}.json"
                out.write_text(
                    json.dumps(parsed_pgn, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                report = load_game_report(out)
                if validate_game_report(report):
                    print("Report is correct")
                else:
                    print("Report is not correct")
                print(f"Отчёт: успешно создан {out}")
            if not parsed_games:
                print("В файле не найдено корректных партий.")
        return parsed_games
    finally:
        engine.quit()


analyze_pgn(
    r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\lichess_study_botvinnik-v-tal-1960-world-championship-match_by_rowrulz_2021.11.29.pgn"
)
analyze_pgn(
    r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\b_Deep Fritz 10 - Kramnik,V (2750) [D10] Man vs Machine Bonn, Germany (2), 27.11.2006.pgn"
)
