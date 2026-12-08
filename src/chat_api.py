"""Persistent per-game chat and cancellable NDJSON responses."""

import asyncio
import json
from contextlib import aclosing
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from src.chat_agent import (
    context_for,
    messages_for,
    move_evidence_for_chat,
    payload,
    run_agent,
)
from src.coach_tools import game_tools
from src.service import board_at


class ChatQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    ply: int = Field(ge=0, le=400)
    mode: Literal["quick", "deep"] = "quick"
    fen: str | None = Field(default=None, max_length=120)
    variation: list[str] = Field(default_factory=list, max_length=64)


def create_chat_router(library, trainer, material_search):
    router = APIRouter()
    active = set()  # In-flight conversations, keyed by game ID.

    def history(id):
        with library().db() as db:
            row = db.execute(
                "SELECT body FROM chat WHERE game_id=?", (str(id),)
            ).fetchone()
        return json.loads(row[0]) if row else []

    @router.get("/api/games/{id}/chat")
    def read(id: UUID):
        library().get(id)
        return {"messages": history(id)}

    @router.delete("/api/games/{id}/chat")
    async def clear(id: UUID):
        if id in active:
            raise HTTPException(409, "Сначала останови текущий ответ.")
        library().get(id)
        with library().db() as db:
            db.execute("DELETE FROM chat WHERE game_id=?", (str(id),))
        return {"messages": []}

    @router.post("/api/games/{id}/chat")
    async def send(id: UUID, body: ChatQuestion, request: Request):
        if trainer is None or not hasattr(trainer, "reserve_request"):
            raise HTTPException(503, "Для разговора с Роком подключи Yandex AI Studio.")
        if not body.question.strip():
            raise HTTPException(400, "Напиши вопрос.")
        if id in active or len(active) >= 2:
            raise HTTPException(409, "Рок ещё отвечает. Попробуй через секунду.")
        game_library = library()
        game = game_library.get(id)
        board = board_at(game, body.ply)
        mainline_fen = board.fen()
        for uci in body.variation:
            move = board.parse_uci(uci)
            if move not in board.legal_moves:
                raise HTTPException(400, "Недопустимый ход в варианте.")
            board.push(move)
        if body.fen and body.fen != board.fen():
            raise HTTPException(409, "Позиция изменилась. Выбери ход и повтори вопрос.")
        report = game_library.analyzed(id, body.mode)
        previous = history(id)
        context = context_for(
            game, board, body.ply, body.mode, report if not body.variation else None
        )
        context["mainline_fen"] = mainline_fen
        context.update(
            move_evidence_for_chat(game, board, body.ply, report, body.question)
        )
        if body.variation:
            context["preview_uci"] = body.variation
        server = game_tools(
            game_library,
            game,
            body.mode,
            report,
            material_search,
            board if body.variation else None,
            current_ply=body.ply,
        )
        messages = messages_for(context, previous, body.question)
        active.add(id)

        async def events():
            answer = []
            tools = []
            variants = []
            try:
                async with (
                    asyncio.timeout(75),
                    aclosing(run_agent(trainer, server, messages)) as response,
                ):
                    async for event in response:
                        if await request.is_disconnected():
                            return
                        match event["type"]:
                            case "delta":
                                answer.append(event["text"])
                            case "reset":
                                answer.clear()
                            case "tool":
                                tools.append(event["name"])
                            case "variants":
                                for variant in event["items"]:
                                    if variant not in variants and len(variants) < 4:
                                        variants.append(variant)
                            case "complete":
                                analysis = context.get("current_board_analysis") or {}
                                lines = analysis.get("lines") or [{}]
                                turn = {
                                    "question": body.question,
                                    "ply": body.ply,
                                    "fen": board.fen(),
                                    "answer": "".join(answer),
                                    "tools": tools,
                                    "variants": variants,
                                    "board_evidence": {
                                        "side_to_move": context["side_to_move"],
                                        "first_line": lines[0].get("pv_san"),
                                    },
                                    "usage": event["usage"],
                                }
                                with game_library.db() as db:
                                    db.execute(
                                        """
                                        INSERT OR REPLACE INTO chat
                                        SELECT ?, ?
                                        WHERE EXISTS (SELECT 1 FROM games WHERE id = ?)
                                        """,
                                        (
                                            str(id),
                                            payload([*previous[-49:], turn]),
                                            str(id),
                                        ),
                                    )
                                event["turn"] = turn
                        yield payload(event) + "\n"
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                message = (
                    "Квота Yandex AI Studio исчерпана. Попробуй позже."
                    if code == 429
                    else f"Yandex AI Studio вернула HTTP {code}."
                )
                yield payload({"type": "error", "message": message}) + "\n"
            except RuntimeError as exc:
                yield payload({"type": "error", "message": str(exc)}) + "\n"
            except (TimeoutError, httpx.RequestError, ValueError, TypeError, KeyError):
                yield (
                    payload(
                        {
                            "type": "error",
                            "message": "Ответ Рока прервался. Можно повторить запрос.",
                        }
                    )
                    + "\n"
                )
            finally:
                active.discard(id)

        return StreamingResponse(
            events(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    return router
