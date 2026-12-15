import os
import shutil
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Literal

import chess
import chess.engine
from pydantic import BaseModel, Field


class Settings(BaseModel, frozen=True):
    depth: int = Field(default=10, ge=1, le=20)
    seconds: float = Field(default=0.25, gt=0, le=2)
    threads: int = Field(default=1, ge=1, le=4)
    hash_mb: int = Field(default=32, ge=8, le=256)
    multipv: int = Field(default=1, ge=1, le=3)


def profile(mode: Literal["quick", "deep"] = "quick", multipv=1):
    if mode not in ("quick", "deep"):
        raise ValueError("Неизвестный режим")
    return Settings(
        depth=10 if mode == "quick" else 17,
        seconds=0.25 if mode == "quick" else 1.5,
        threads=os.getenv("STOCKFISH_THREADS", "1"),
        hash_mb=os.getenv("STOCKFISH_HASH", "32"),
        multipv=multipv,
    )


def engine_binary(path=None):
    binary = shutil.which(str(path or os.getenv("STOCKFISH_PATH") or "stockfish"))
    if not binary:
        raise RuntimeError("Установите Stockfish и укажите STOCKFISH_PATH")
    return Path(binary).resolve()


@contextmanager
def engine_session(settings, path=None):
    engine = None
    try:
        engine = chess.engine.SimpleEngine.popen_uci(
            str(engine_binary(path)), timeout=8
        )
        engine.configure({"Threads": settings.threads, "Hash": settings.hash_mb})
        yield engine
    except (OSError, TimeoutError, chess.engine.EngineError) as exc:
        raise RuntimeError("Ошибка запуска или ответа Stockfish") from exc
    finally:
        if engine:
            with suppress(OSError, TimeoutError, chess.engine.EngineError):
                engine.quit()
            engine.close()


def classify_cpl(cpl_score: int) -> str:
    for limit, label in [(20, "Хороший ход"), (50, "Неточность"), (100, "Ошибка")]:
        if cpl_score <= limit:
            return label
    return "Зевок"


def score_view(score):
    mate = score.mate()
    return {
        "cp": score.score(),
        "mate": mate,
        "mate_winning": score > chess.engine.Cp(0) if mate is not None else None,
    }


def line_data(board, score, pv):
    copy = board.copy(stack=False)
    san = []
    for move in pv:
        san.append(copy.san(move))
        copy.push(move)
    return {
        "white": score_view(score.white()),
        "black": score_view(score.black()),
        "pv_uci": [move.uci() for move in pv],
        "pv_san": san,
    }


def position(board, engine, settings):
    outcome = board.outcome()
    if outcome:
        score = chess.engine.Cp(0) if outcome.winner is None else chess.engine.Mate(0)
        lines = [line_data(board, chess.engine.PovScore(score, board.turn), [])]
    else:
        infos = engine.analyse(
            board,
            chess.engine.Limit(depth=settings.depth, time=settings.seconds),
            multipv=settings.multipv,
        )
        lines = [line_data(board, info["score"], info.get("pv", [])) for info in infos]
    return {
        "lines": lines,
        "terminal": outcome.termination.name if outcome else None,
        "depth": min((info.get("depth", 0) for info in infos), default=0)
        if not outcome
        else 0,
        "engine": engine.id["name"],
        "settings": settings.model_dump(),
    }


def compare(before, after, color):
    best_line = before["lines"][0]
    player_score_before, player_score_after = best_line[color], after["lines"][0][color]
    cpl = None
    if player_score_before["cp"] is not None and player_score_after["cp"] is not None:
        cpl = max(0, player_score_before["cp"] - player_score_after["cp"])
        classification = classify_cpl(cpl)
    elif player_score_before["mate_winning"] and not player_score_after["mate_winning"]:
        classification = "Пропущенный мат"
    elif (
        player_score_after["mate_winning"] is False
        and player_score_before["mate_winning"] is not False
    ):
        classification = "Допущен мат"
    elif (
        player_score_before["mate_winning"] is False
        and player_score_after["cp"] is not None
    ):
        classification = "Уход от мата"
    else:
        classification = "Форсированный мат"
    return {
        "cpl": cpl,
        "classification": classification,
        "analysis_status": "success" if cpl is not None else "needs_manual",
        "best_move_uci": next(iter(best_line["pv_uci"]), None),
        "best_move_san": next(iter(best_line["pv_san"]), None),
        "before": before,
        "after": after,
        "player_before": player_score_before,
        "player_after": player_score_after,
    }


def analyze_game(game, engine, settings, progress=None):
    board = chess.Board(game["initial_fen"])
    before = position(board, engine, settings)
    analyzed_moves = []
    for game_move in game["moves"]:
        board.push_uci(game_move["uci"])
        after = position(board, engine, settings)
        analyzed_moves.append(
            {**game_move, **compare(before, after, game_move["color"])}
        )
        before = after
        if progress:
            progress(len(analyzed_moves))
    return analyzed_moves


def analyze_move(fen_before, fen_after, color, engine):
    settings = Settings(depth=12)
    result = compare(
        position(chess.Board(fen_before), engine, settings),
        position(chess.Board(fen_after), engine, settings),
        color,
    )
    return tuple(
        result[k] for k in ("cpl", "best_move_uci", "best_move_san", "classification")
    )
