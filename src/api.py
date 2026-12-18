import asyncio
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID

import chess
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.analyzer.review import key_moments
from src.analyzer.stockfish import profile
from src.chat_api import create_chat_router
from src.lyceum.game_coach import coach_game
from src.lyceum.memory import facts, propose
from src.lyceum.review import remembered_habits, study_review
from src.lyceum.router import create_lyceum_router
from src.lyceum.store import Home
from src.parser.pgn_export import annotated_pgn
from src.parser.pgn_parser import MAX_BYTES
from src.rag.lesson import RagTrainer
from src.rag.search import KNOWLEDGE_DIR, StudySearch, WikibooksSearch
from src.service import Library, parse_board
from src.trainer import Trainer, evidence
from src.yandex_trainer import configured_trainer

log = logging.getLogger(__name__)
Mode = Literal["quick", "deep"]
Side = Literal["white", "black"]
PlayerLevel = Literal["beginner", "club", "advanced"]


class WebFiles(StaticFiles):
    def file_response(self, full_path, stat_result, scope, status_code=200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        if Path(full_path).suffix in {".html", ".css", ".js"}:
            response.headers["Cache-Control"] = "no-cache"
        return response


class Variation(BaseModel):
    fen: str = Field(max_length=120)
    moves: list[str] = Field(min_length=1, max_length=64)


class PositionRequest(BaseModel):
    fen: str = Field(min_length=1, max_length=120)
    mode: Mode = "quick"


class Question(BaseModel):
    question: str = Field(default="", max_length=1000)


class StudyHabit(BaseModel):
    code: str = Field(max_length=32)


def create_app(
    path=None,
    trainer: Trainer | None = None,
    material_search=None,
    *,
    lesson_trainer: Trainer | None = None,
    study_home: Home | None = None,
):
    study_home = study_home if study_home is not None else Home()
    coach_trainer = lesson_trainer if lesson_trainer is not None else trainer
    lock = threading.RLock()
    active = {}
    coach_slot = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        app.state.library = Library(path)
        with ThreadPoolExecutor(max_workers=1) as pool:
            app.state.pool = pool
            yield

    app = FastAPI(title="AI Chess Trainer", lifespan=lifespan)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"detail": exc.args[0]}, 404)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, 400)

    @app.exception_handler(RuntimeError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": str(exc)}, 503)

    def lib():
        return app.state.library

    def saved(id, mode):
        return lib().analysis_key(id, mode)

    # Capabilities and tools used by the board.
    @app.get("/api/trainer")
    def trainer_status():
        return {"connected": trainer is not None}

    @app.post("/api/variation")
    def variation(body: Variation):
        board = parse_board(body.fen)
        positions = []
        for uci in body.moves:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                raise ValueError("Недопустимый ход")
            board.push(move)
            positions.append(board.fen())
        return {"positions": positions}

    @app.post("/api/position/analysis")
    def analyze_position(body: PositionRequest):
        fields = body.fen.split()
        if len(fields) != 6:
            raise ValueError(
                "Вставь строку FEN целиком. В ней должно быть шесть полей."
            )
        try:
            board = chess.Board(" ".join(fields))
        except ValueError:
            raise ValueError(
                "Не удалось прочитать FEN. Проверь запись или вставь пример."
            ) from None
        for color, name in ((chess.WHITE, "белых"), (chess.BLACK, "чёрных")):
            if len(board.pieces(chess.PAWN, color)) > 8:
                raise ValueError(
                    f"В позиции больше восьми пешек у {name}. Проверь расстановку."
                )
        if not board.is_valid():
            raise ValueError(
                "Расстановка недопустима. Проверь королей, очередь хода и права на рокировку."
            )
        return {
            "fen": board.fen(),
            "side": chess.COLOR_NAMES[board.turn],
            **lib().inspect(board, profile(body.mode, 2)),
        }

    # PGN library.
    @app.get("/api/games")
    def games():
        return lib().games()

    @app.post("/api/games")
    async def import_games(request: Request):
        if (
            request.headers.get("content-type", "").split(";")[0]
            != "application/x-chess-pgn"
        ):
            raise HTTPException(415, "Требуется application/x-chess-pgn")
        data = bytearray()
        async for part in request.stream():
            if len(data) + len(part) > MAX_BYTES:
                raise HTTPException(413, "PGN превышает 512 КБ")
            data.extend(part)
        result = lib().import_text(data.decode("utf-8-sig"))
        return {
            "ids": [g["game_id"] for g in result["games"]],
            "errors": result["errors"],
        }

    @app.get("/api/games/{id}")
    def game(id: UUID):
        return lib().get(id)

    @app.delete("/api/games/{id}")
    def delete(id: UUID, confirmed: bool = False):
        if not confirmed:
            raise HTTPException(403, "Подтверди удаление партии.")
        with lock:
            if active.get("id") == str(id) and active.get("status") == "running":
                raise HTTPException(409, "Дождитесь окончания анализа")
            lib().delete(id)
        return {"deleted": True}

    # The background worker persists the report; the routes below expose its progress.
    def run(game, mode, settings, key):
        def progress(count):
            with lock:
                active["done"] = count

        try:
            rows = lib().report(game, settings, progress)
            with lock, lib().db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO reports VALUES (?,?,?)",
                    (game["game_id"], mode, key),
                )
                active.update(status="complete", done=len(rows))
        except Exception as exc:
            log.exception("Game analysis failed", extra={"game_id": game["game_id"]})
            with lock:
                active.update(status="error", error=str(exc))

    @app.post("/api/games/{id}/analysis")
    def start(id: UUID, mode: Mode = "quick"):
        game = lib().get(id)
        settings = profile(mode, 2)
        key = lib().game_key(game, settings)
        with lock:
            if saved(id, mode) == key:
                return {"status": "complete"}
            if active.get("status") == "running":
                if active["key"] == key and active["id"] == str(id):
                    return active.copy()
                raise HTTPException(409, "Движок занят другой партией")
            active.clear()
            active.update(
                status="running",
                id=str(id),
                mode=mode,
                key=key,
                done=0,
                total=len(game["moves"]),
            )
            app.state.pool.submit(run, game, mode, settings, key)
            return active.copy()

    @app.get("/api/games/{id}/analysis")
    def status(id: UUID, mode: Mode = "quick"):
        lib().get(id)
        with lock:
            if (
                active.get("id") == str(id)
                and active.get("mode") == mode
                and active["status"] != "complete"
            ):
                return active.copy()
            key = saved(id, mode)
        if not key:
            return {"status": "idle"}
        rows = lib().analyzed(id, mode)
        return {"status": "complete", "moves": rows, "key_moments": key_moments(rows)}

    @app.get("/api/games/{id}/export.pgn")
    def export_pgn(id: UUID, mode: Mode = "quick"):
        game = lib().get(id)
        rows = lib().analyzed(id, mode)
        if rows is None:
            raise HTTPException(409, "Сначала выполните анализ в выбранном режиме")
        return Response(
            annotated_pgn(game, rows),
            media_type="application/x-chess-pgn; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="chess-{id}.pgn"'},
        )

    @app.get("/api/games/{id}/moves/{ply}")
    def selected_move(id: UUID, ply: int, mode: Mode = "quick"):
        game = lib().get(id)
        if not 1 <= ply <= len(game["moves"]):
            raise ValueError("Полуход вне партии")
        key = saved(id, mode)
        rows = lib().analyzed(id, mode) if key else game["moves"]
        return rows[ply - 1]

    @app.post("/api/games/{id}/trainer/{ply}")
    def coach(id: UUID, ply: int, body: Question, mode: Mode = "quick"):
        game = lib().get(id)
        if coach_trainer is None:
            return {"connected": False}
        key = saved(id, mode)
        if not key:
            raise HTTPException(409, "Сначала выполните анализ")
        lesson = coach_trainer.explain(
            evidence(game, lib().cached(key), ply), body.question
        )
        return {
            "connected": True,
            "lesson": lesson.model_dump(exclude={"exercise": {"expected"}}),
        }

    def review_data(id, mode, color):
        game = lib().get(id)
        rows = lib().analyzed(id, mode)
        if not rows:
            raise HTTPException(409, "Сначала выполните анализ партии")
        return game, rows, lib().related_analysis(game, color, mode)

    def learning_report(id, mode, color):
        game, rows, related = review_data(id, mode, color)
        return {
            **study_review(rows, color, related=related),
            "player": game["metadata"].get(color),
        }

    @app.get("/api/games/{id}/study-review")
    def game_study(id: UUID, color: Literal["white", "black"], mode: Mode = "quick"):
        report = learning_report(id, mode, color)
        report["remembered"] = remembered_habits(facts(study_home))
        return report

    @app.post("/api/games/{id}/study-review/coach")
    async def coach_review(
        id: UUID, color: Side, mode: Mode = "quick", level: PlayerLevel = "club"
    ):
        if coach_slot.locked():
            raise HTTPException(409, "Рок уже разбирает партию. Дождись ответа.")
        async with coach_slot:
            game, rows, related = await asyncio.to_thread(review_data, id, mode, color)
            report = await coach_game(
                lib(), game, rows, color, mode, level, study_home, trainer, related
            )
        report["player"] = game["metadata"].get(color)
        report["remembered"] = remembered_habits(facts(study_home))
        return report

    @app.post("/api/games/{id}/study-review")
    def remember_habit(
        id: UUID,
        body: StudyHabit,
        color: Literal["white", "black"],
        mode: Mode = "quick",
    ):
        report = learning_report(id, mode, color)
        habit = next(
            (row for row in report["habits"] if row["code"] == body.code), None
        )
        if habit is None:
            raise HTTPException(404, "В анализе нет такой повторяющейся ошибки")
        return propose(study_home, "remember", habit["text"], habit=habit["code"])

    app.include_router(create_lyceum_router(study_home, judge_provider=trainer))
    app.include_router(create_chat_router(lib, trainer, material_search, study_home))
    app.mount(
        "/",
        WebFiles(directory=Path(__file__).with_name("web"), html=True),
        name="web",
    )
    return app


def configured_app():
    trainer = configured_trainer()
    search = WikibooksSearch(KNOWLEDGE_DIR)
    study_path = os.getenv("CHESS_STUDY_HOME")
    return create_app(
        study_home=Home(Path(study_path)) if study_path else None,
        trainer=trainer,
        material_search=StudySearch(search),
        lesson_trainer=RagTrainer(search, KNOWLEDGE_DIR, classifier=trainer),
    )


app = configured_app()
