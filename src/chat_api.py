"""Page-session chat with cancellable NDJSON responses."""

import asyncio
from collections import OrderedDict
from contextlib import aclosing
from typing import Annotated, Literal
from uuid import UUID, uuid4

import chess
import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from src.assistant_boundaries import overrides_instructions, requires_judge
from src.chat_agent import (
    call_tool,
    context_for,
    messages_for,
    move_evidence_for_chat,
    payload,
    run_agent,
)
from src.chat_cache import (
    ZERO_USAGE,
    CachedTurn,
    chess_history,
    local_reply,
    repeatable_question,
)
from src.chess_answers import (
    ALTERNATIVE,
    blocked_move_answer,
    brilliant_answer,
    brilliant_move,
    candidate_answer,
    candidate_start,
    gain_answer,
    gain_color,
    improvement_answer,
    improvement_move,
)
from src.coach_tools import game_tools
from src.lyceum.audit import record
from src.rag.search import (
    asks_for_source,
    source_links,
    teaching_excerpts,
    wants_material,
)
from src.security_judge import SecurityJudge
from src.service import board_at
from src.yandex_trainer import CHESS_ONLY_REPLY

MAX_ACTIVE_REPLIES = 2
MAX_CONVERSATIONS = 64
MAX_TURNS_PER_CONVERSATION = 50
MOVE_LABEL_FIELDS = ("ply", "move_number", "color", "san")
TACTICAL_ANCHOR_FIELDS = (
    "san",
    "previous_move",
    "escapes_capture",
    "answers_new_threats",
)


class ChatQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    ply: int = Field(ge=0, le=400)
    mode: Literal["quick", "deep"] = "quick"
    fen: str | None = Field(default=None, max_length=120)
    variation: list[str] = Field(default_factory=list, max_length=64)


def completed_turn(question, position_fen, context, answer, tools, variants, usage):
    """Keep the saved turn separate from the streamed provider events."""
    analysis = context.get("current_board_analysis") or {}
    first_line = (analysis.get("lines") or [{}])[0]
    named_moves = context.get("named_played_moves") or []
    named_move = named_moves[0] if len(named_moves) == 1 else None
    discussed_move = None
    if named_move is not None:
        discussed_move = {field: named_move[field] for field in MOVE_LABEL_FIELDS}

    move_evidence = named_move or context.get("move_into_current_board")
    tactical_anchor = None
    threat_chain = None
    if move_evidence:
        tactical_anchor = {
            field: move_evidence[field]
            for field in TACTICAL_ANCHOR_FIELDS
            if move_evidence.get(field)
        }
        threat_chain = move_evidence.get("verified_threat_chain")

    return {
        "question": question.question,
        "ply": question.ply,
        "fen": position_fen,
        "discussed_move": discussed_move,
        "tactical_anchor": tactical_anchor,
        "verified_threat_chain": threat_chain,
        "answer": answer,
        "tools": tools,
        "variants": variants,
        "board_evidence": {
            "side_to_move": context["side_to_move"],
            "first_line": first_line.get("pv_san"),
        },
        "usage": usage,
    }


def create_chat_router(library, trainer, material_search, audit_home=None):
    router = APIRouter()
    active = set()
    conversations = OrderedDict()  # (page session, game ID) -> recent exchanges
    last_replies = {}
    judge = SecurityJudge()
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
        last_replies.pop(key, None)
        return {"messages": []}

    @router.post("/api/games/{id}/chat")
    async def send(
        id: UUID, body: ChatQuestion, request: Request, session: session_header = None
    ):
        key = (session or default_session, id)
        blocked_instruction = overrides_instructions(body.question)
        social_answer = (
            CHESS_ONLY_REPLY if blocked_instruction else local_reply(body.question)
        )
        if social_answer is None and (
            trainer is None or not hasattr(trainer, "classify_topic")
        ):
            raise HTTPException(503, "Для разговора с Роком подключи Yandex AI Studio.")
        if not body.question.strip():
            raise HTTPException(400, "Напиши вопрос.")
        if key in active or len(active) >= MAX_ACTIVE_REPLIES:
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
        dialogue = chess_history(previous)
        request_key = None
        active.add(key)

        def remember(turn, cache_key=None):
            recent_turns = previous[-(MAX_TURNS_PER_CONVERSATION - 1) :]
            conversations[key] = [*recent_turns, turn]
            conversations.move_to_end(key)
            if len(conversations) > MAX_CONVERSATIONS:
                evicted, _ = conversations.popitem(last=False)
                last_replies.pop(evicted, None)
            if turn.get("small_talk") or turn.get("cached"):
                return
            if cache_key is None:
                last_replies.pop(key, None)
            else:
                last_replies[key] = CachedTurn.save(cache_key, turn)

        def exact_reply(
            answer,
            usage,
            tools,
            *,
            move=None,
            variants=None,
            candidate=None,
            small_talk=False,
        ):
            reply_ply = candidate.ply if candidate else body.ply
            reply_board = candidate.board if candidate else board
            context = {"side_to_move": chess.COLOR_NAMES[reply_board.turn]}
            question = body.model_copy(update={"ply": reply_ply})
            turn = completed_turn(
                question,
                reply_board.fen(),
                context,
                answer,
                tools,
                variants or [],
                usage,
            )
            if move is not None:
                turn["discussed_move"] = {
                    field: move[field] for field in MOVE_LABEL_FIELDS
                }
            if small_talk:
                turn["small_talk"] = True
            remember(turn, request_key)
            return payload({"type": "complete", "turn": turn}) + "\n"

        async def events():
            nonlocal request_key
            answer_fragments = []
            called_tools = []
            verified_variants = []
            material_sources = {}
            try:
                if await request.is_disconnected():
                    return
                if social_answer is not None:
                    if blocked_instruction and audit_home is not None:
                        record(
                            audit_home,
                            agent="rok",
                            event="role_override",
                            status="blocked",
                        )
                    yield exact_reply(
                        social_answer, dict(ZERO_USAGE), [], small_talk=True
                    )
                    return
                if repeatable_question(body.question):
                    request_key = (
                        body.question.strip(),
                        body.ply,
                        board.fen(),
                        tuple(body.variation),
                        body.mode,
                        game_library.analysis_key(id, body.mode),
                    )
                    cached = last_replies.get(key)
                    if cached and (turn := cached.replay(request_key, body.question)):
                        remember(turn)
                        yield payload({"type": "complete", "turn": turn}) + "\n"
                        return
                if requires_judge(body.question):
                    allowed, topic_usage = await judge.check(
                        body.question, trainer, audit_home
                    )
                else:
                    recent_questions = [
                        turn["question"][:180] for turn in dialogue[-2:]
                    ]
                    allowed, topic_usage = await asyncio.to_thread(
                        trainer.classify_topic, body.question, recent_questions
                    )
                    if audit_home is not None:
                        record(
                            audit_home,
                            agent="rok",
                            event="classify_topic",
                            **topic_usage,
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
                if answer := blocked_move_answer(body.question, board):
                    yield exact_reply(answer, topic_usage, [])
                    return
                show_line = bool(ALTERNATIVE.search(body.question))
                if candidate := candidate_start(
                    body.question,
                    game,
                    board,
                    body.ply,
                    has_preview=bool(body.variation),
                    show_line=show_line,
                ):
                    async with asyncio.timeout(75):
                        answer, variants = await candidate_answer(
                            game_library, candidate, body.mode, show_line=show_line
                        )
                    if not await request.is_disconnected():
                        yield exact_reply(
                            answer,
                            topic_usage,
                            [],
                            variants=variants,
                            candidate=candidate,
                        )
                    return

                report = game_library.analyzed(id, body.mode)
                if report and not body.variation and not wants_material(body.question):
                    move = brilliant_move(body.question, game["moves"], body.ply)
                    if move is not None:
                        analysis = report[move["ply"] - 1]
                        answer = brilliant_answer(game, analysis, body.mode)
                        yield exact_reply(answer, topic_usage, [], move=move)
                        return
                    move = improvement_move(body.question, game["moves"], body.ply)
                    if move is not None:
                        analysis = report[move["ply"] - 1]
                        answer, variants = improvement_answer(game, analysis)
                        yield exact_reply(
                            answer, topic_usage, [], move=move, variants=variants
                        )
                        return
                server = game_tools(
                    game_library,
                    game,
                    body.mode,
                    report,
                    material_search,
                    board if body.variation else None,
                    current_ply=body.ply,
                )
                if color := gain_color(body.question):
                    tool = "get_biggest_gain"
                    yield payload({"type": "tool", "name": tool}) + "\n"
                    try:
                        async with asyncio.timeout(75):
                            result = await call_tool(
                                server, tool, {"color": color}, audit_home=audit_home
                            )
                    except ToolError as exc:
                        message = str(exc.__cause__ or exc)
                        yield payload({"type": "error", "message": message}) + "\n"
                        return
                    if not await request.is_disconnected():
                        move = result.structured_content["move"]
                        yield exact_reply(
                            gain_answer(move), topic_usage, [tool], move=move
                        )
                    return

                context = context_for(
                    game,
                    board,
                    body.ply,
                    body.mode,
                    report if not body.variation else None,
                )
                context["mainline_fen"] = mainline_fen
                if material_search is not None and wants_material(body.question):
                    materials = await asyncio.to_thread(
                        material_search.search, body.question, 3
                    )
                    sources = source_links(materials)
                    if not sources and asks_for_source(body.question):
                        yield exact_reply(
                            "В учебной базе Рока нет подходящего источника по этой теме.",
                            topic_usage,
                            [],
                        )
                        return
                    context["teaching_material"] = teaching_excerpts(materials)
                    material_sources.update(
                        (source["url"], source) for source in sources
                    )
                if not show_line:
                    context.update(
                        move_evidence_for_chat(
                            game, board, body.ply, report, body.question
                        )
                    )
                    if "teaching_material" in context:
                        context.pop("move_into_current_board", None)
                    if not context.get("named_played_moves") and dialogue:
                        for prior_turn in reversed(dialogue[-3:]):
                            if prior_anchor := prior_turn.get("tactical_anchor"):
                                context["previously_discussed_tactics"] = prior_anchor
                                break
                if body.variation:
                    context["preview_uci"] = body.variation
                messages = messages_for(context, dialogue, body.question)
                async with (
                    asyncio.timeout(75),
                    aclosing(
                        run_agent(trainer, server, messages, audit_home=audit_home)
                    ) as response,
                ):
                    async for event in response:
                        if await request.is_disconnected():
                            return
                        match event["type"]:
                            case "delta":
                                answer_fragments.append(event["text"])
                            case "reset":
                                answer_fragments.clear()
                            case "tool":
                                called_tools.append(event["name"])
                            case "variants":
                                for variant in event["items"]:
                                    if (
                                        variant not in verified_variants
                                        and len(verified_variants) < 4
                                    ):
                                        verified_variants.append(variant)
                            case "sources":
                                for source in event["items"]:
                                    material_sources[source["url"]] = source
                            case "complete":
                                if audit_home is not None:
                                    record(
                                        audit_home,
                                        agent="rok",
                                        event="answer",
                                        **event["usage"],
                                    )
                                for counter, count in topic_usage.items():
                                    event["usage"][counter] += count
                                turn = completed_turn(
                                    body,
                                    board.fen(),
                                    context,
                                    "".join(answer_fragments),
                                    called_tools,
                                    verified_variants,
                                    event["usage"],
                                )
                                if material_sources:
                                    turn["sources"] = list(material_sources.values())[
                                        :3
                                    ]
                                cacheable = event.pop("cacheable")
                                remember(turn, request_key if cacheable else None)
                                event["turn"] = turn
                        yield payload(event) + "\n"
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if audit_home is not None:
                    record(
                        audit_home,
                        agent="rok",
                        event="provider",
                        status="error",
                        error=f"HTTP {code}",
                    )
                message = (
                    "Квота Yandex AI Studio исчерпана. Попробуй позже."
                    if code == 429
                    else f"Yandex AI Studio вернула HTTP {code}."
                )
                yield payload({"type": "error", "message": message}) + "\n"
            except RuntimeError as exc:
                if audit_home is not None:
                    record(
                        audit_home,
                        agent="rok",
                        event="reply_error",
                        status="error",
                        error=type(exc).__name__,
                    )
                yield payload({"type": "error", "message": str(exc)}) + "\n"
            except (
                TimeoutError,
                httpx.RequestError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                AttributeError,
            ) as exc:
                if audit_home is not None:
                    record(
                        audit_home,
                        agent="rok",
                        event="reply_error",
                        status="error",
                        error=type(exc).__name__,
                    )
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
