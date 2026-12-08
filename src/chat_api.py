"""Page-session chat with cancellable NDJSON responses."""

import asyncio
from collections import OrderedDict
from contextlib import aclosing
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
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
from src.yandex_trainer import CHESS_ONLY_REPLY


class ChatQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    ply: int = Field(ge=0, le=400)
    mode: Literal["quick", "deep"] = "quick"
    fen: str | None = Field(default=None, max_length=120)
    variation: list[str] = Field(default_factory=list, max_length=64)


def create_chat_router(library, trainer, material_search):
    router = APIRouter()
    active = set()
    conversations = OrderedDict()  # (page session, game ID) -> recent exchanges
    default_session = uuid4()  # For local API callers without a browser session header.
    session_header = Annotated[UUID | None, Header(alias="X-Chat-Session")]

    @router.get("/api/games/{id}/chat")
    async def read(id: UUID, session: session_header = None):
        library().get(id)
        key = (session or default_session, id)
        return {"messages": conversations.get(key, [])}

    @router.delete("/api/games/{id}/chat")
    async def clear(id: UUID, session: session_header = None):
        key = (session or default_session, id)
        if key in active:
            raise HTTPException(409, "Сначала останови текущий ответ.")
        library().get(id)
        conversations.pop(key, None)
        return {"messages": []}

    @router.post("/api/games/{id}/chat")
    async def send(
        id: UUID, body: ChatQuestion, request: Request, session: session_header = None
    ):
        key = (session or default_session, id)
        if trainer is None or not hasattr(trainer, "classify_topic"):
            raise HTTPException(503, "Для разговора с Роком подключи Yandex AI Studio.")
        if not body.question.strip():
            raise HTTPException(400, "Напиши вопрос.")
        if key in active or len(active) >= 2:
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
        previous = conversations.get(key, [])
        active.add(key)

        async def events():
            answer = []
            tools = []
            variants = []
            try:
                recent_questions = [turn["question"][:180] for turn in previous[-2:]]
                allowed, topic_usage = await asyncio.to_thread(
                    trainer.classify_topic, body.question, recent_questions
                )
                if await request.is_disconnected():
                    return
                if not allowed:
                    yield (
                        payload(
                            {
                                "type": "complete",
                                "turn": {
                                    "question": body.question,
                                    "ply": body.ply,
                                    "fen": board.fen(),
                                    "answer": CHESS_ONLY_REPLY,
                                    "tools": [],
                                    "usage": topic_usage,
                                },
                            }
                        )
                        + "\n"
                    )
                    return
                report = game_library.analyzed(id, body.mode)
                context = context_for(
                    game,
                    board,
                    body.ply,
                    body.mode,
                    report if not body.variation else None,
                )
                context["mainline_fen"] = mainline_fen
                context.update(
                    move_evidence_for_chat(game, board, body.ply, report, body.question)
                )
                if not context.get("named_played_moves") and previous:
                    for prior_turn in reversed(previous[-3:]):
                        if prior_anchor := prior_turn.get("tactical_anchor"):
                            context["previously_discussed_tactics"] = prior_anchor
                            break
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
                                for counter, count in topic_usage.items():
                                    event["usage"][counter] += count
                                analysis = context.get("current_board_analysis") or {}
                                lines = analysis.get("lines") or [{}]
                                named = context.get("named_played_moves") or []
                                discussed = (
                                    {
                                        field: named[0][field]
                                        for field in (
                                            "ply",
                                            "move_number",
                                            "color",
                                            "san",
                                        )
                                    }
                                    if len(named) == 1
                                    else None
                                )
                                source = (
                                    named[0]
                                    if len(named) == 1
                                    else context.get("move_into_current_board")
                                )
                                anchor = (
                                    {
                                        field: source[field]
                                        for field in (
                                            "san",
                                            "previous_move",
                                            "escapes_capture",
                                            "answers_new_threats",
                                        )
                                        if source.get(field)
                                    }
                                    if source
                                    else None
                                )
                                turn = {
                                    "question": body.question,
                                    "ply": body.ply,
                                    "fen": board.fen(),
                                    "discussed_move": discussed,
                                    "tactical_anchor": anchor,
                                    "verified_threat_chain": source.get(
                                        "verified_threat_chain"
                                    )
                                    if source
                                    else None,
                                    "answer": "".join(answer),
                                    "tools": tools,
                                    "variants": variants,
                                    "board_evidence": {
                                        "side_to_move": context["side_to_move"],
                                        "first_line": lines[0].get("pv_san"),
                                    },
                                    "usage": event["usage"],
                                }
                                conversations[key] = [*previous[-49:], turn]
                                conversations.move_to_end(key)
                                if len(conversations) > 64:
                                    conversations.popitem(last=False)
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
            except (
                TimeoutError,
                httpx.RequestError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                AttributeError,
            ):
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
                active.discard(key)

        return StreamingResponse(
            events(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    return router
