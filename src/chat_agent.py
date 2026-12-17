"""Yandex streaming and bounded MCP tool calling for Rok."""

import asyncio
import json
from pathlib import Path

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from src.analyzer.move_effects import mentioned_moves, principal_reply
from src.analyzer.threats import tactical_context
from src.assistant_boundaries import clean_evidence
from src.chess_answers import brilliant_evidence
from src.coach_tools import move_summary, next_move_facts
from src.lyceum.audit import record
from src.rag.search import source_links, teaching_excerpts
from src.service import board_at
from src.yandex_trainer import ENDPOINT

SYSTEM = Path(__file__).with_name("rok.md").read_text(encoding="utf-8")
MAX_TOOL_CALLS = 6
MAX_ROUNDS = 4


def payload(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


async def call_tool(server, name, args, *, audit_home=None, agent="rok"):
    # MCP sync handlers run off the ASGI loop. Stockfish keeps its own slot and timeout.
    if audit_home is not None:
        known = {tool.name for tool in await server.list_tools()}
        event = name if name in known else "unknown_tool"
    try:
        result = await asyncio.to_thread(
            lambda: asyncio.run(server.call_tool(name, args))
        )
    except Exception as error:
        if audit_home is not None:
            record(
                audit_home,
                agent=agent,
                event=event,
                status="error",
                error=type(error).__name__,
            )
        raise
    if audit_home is not None:
        record(
            audit_home,
            agent=agent,
            event=event,
            status="error" if result.is_error else "ok",
        )
    return result


def context_for(game, board, ply, mode, report):
    moves = game["moves"]
    context = {
        "ply": ply,
        "fen": board.fen(),
        "side_to_move": "white" if board.turn else "black",
        "mode": mode,
        "plies": len(moves),
        "metadata": {
            key: (game["metadata"].get(key) or "")[:120]
            for key in ("white", "black", "result", "eco", "event")
        },
        "nearby": [
            [row["ply"], row["san"]] for row in moves[max(0, ply - 2) : ply + 2]
        ],
    }
    if ply and not report:
        context["last_played_move"] = {
            key: moves[ply - 1][key] for key in ("ply", "move_number", "color", "san")
        }
    if report:
        if ply:
            context["last_played_move"] = move_summary(report[ply - 1])
            context["last_played_move"]["best_before_that_move"] = context[
                "last_played_move"
            ].pop("best_move_san")
        result = report[ply - 1]["after"] if ply else report[0]["before"]
        lines = result["lines"]
        side = context["side_to_move"]
        context["current_board_analysis"] = {
            "terminal": result["terminal"],
            "lines": [
                {"pv_san": line["pv_san"][:5], "side_to_move_score": line[side]}
                for line in lines
            ],
        }
        context["first_move_facts"] = next_move_facts(
            board, lines[0] if lines else None
        )
    return context


def move_evidence_for_chat(game, board, ply, report, question):
    moves = game["moves"]
    named_moves = mentioned_moves(question, moves, ply)
    evidence = {}
    if named_moves:
        evidence["named_played_moves"] = []
        for row in named_moves:
            origin = board_at(game, row["ply"] - 1)
            played = origin.parse_uci(row["uci"])
            facts = tactical_context(origin, played)
            facts.update(ply=row["ply"], move_number=row["move_number"])
            if report:
                origin.push(played)
                analysis = report[row["ply"] - 1]
                line = analysis["after"]["lines"][0]
                facts["stockfish_reply"] = principal_reply(origin, line["pv_uci"])
                facts["quality_label"] = analysis.get("quality_label")
                if analysis.get("quality") == "brilliant":
                    facts["brilliant_evidence"] = brilliant_evidence(analysis, origin)
                facts["stockfish_alternatives"] = [
                    {"san": choice["pv_san"][0], "mover_score": choice[row["color"]]}
                    for choice in analysis["before"]["lines"]
                    if choice["pv_san"]
                ]
            evidence["named_played_moves"].append(
                {key: value for key, value in facts.items() if value}
            )
    elif ply or board.move_stack:
        origin = board.copy()
        played = origin.pop()
        facts = tactical_context(origin, played)
        if report and ply and len(board.move_stack) == ply:
            analysis = report[ply - 1]
            facts["quality_label"] = analysis.get("quality_label")
            if analysis.get("quality") == "brilliant":
                facts["brilliant_evidence"] = brilliant_evidence(analysis, board)
        evidence["move_into_current_board"] = {
            key: value for key, value in facts.items() if value
        }
    return evidence


def messages_for(context, history, question):
    messages = [{"role": "system", "content": SYSTEM}]
    # Keep the latest complete exchanges and a bounded extract of older questions.
    older = [
        f"ply {turn['ply']}: {turn['question'][:110]}"
        for turn in history[:-3]
        if turn.get("answer")
    ]
    if older:
        messages.append(
            {
                "role": "user",
                "content": "Темы предыдущих вопросов: " + "; ".join(older[-6:]),
            }
        )
    for turn in history[-3:]:
        messages.extend(
            [
                {
                    "role": "user",
                    "content": payload(
                        {
                            "ply": turn["ply"],
                            "fen": turn["fen"],
                            "question": turn["question"][:500],
                            "board_evidence": turn.get("board_evidence"),
                            "discussed_move": turn.get("discussed_move"),
                        }
                    ),
                },
                {"role": "assistant", "content": turn["answer"][:650]},
            ]
        )
    messages.append(
        {
            "role": "user",
            "content": payload({"position": context, "question": question}),
        }
    )
    return messages


async def run_agent(provider, server, messages, *, audit_home=None):
    tools = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.input_schema,
            },
        }
        for t in await server.list_tools()
    ]
    tool_call_count = 0
    tool_failed = False
    usage_totals = {"prompt_tokens": 0, "completion_tokens": 0}
    async with httpx.AsyncClient(timeout=30) as client:
        for round_index in range(MAX_ROUNDS):
            request_body = {
                **provider.generation_options(),
                "messages": messages,
                "max_tokens": provider.max_output_tokens,
                "stream": True,
                "stream_options": {"include_usage": True},
            }
            if round_index < MAX_ROUNDS - 1 and tool_call_count < MAX_TOOL_CALLS:
                request_body.update(tools=tools, tool_choice="auto")
            provider.reserve_request()
            tool_calls = {}
            answer_fragments = []
            stream_finished = False
            stopped = False
            async with client.stream(
                "POST", ENDPOINT, headers=provider.headers(), json=request_body
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        stream_finished = True
                        break
                    chunk = json.loads(data)
                    for key in usage_totals:
                        usage_totals[key] += (chunk.get("usage") or {}).get(key, 0) or 0
                    for choice in chunk.get("choices", []):
                        stream_finished |= choice.get("finish_reason") is not None
                        stopped |= choice.get("finish_reason") == "stop"
                        message_delta = choice.get("delta") or {}
                        if value := message_delta.get("content"):
                            answer_fragments.append(value)
                            yield {"type": "delta", "text": value}
                        for call in message_delta.get("tool_calls", []):
                            entry = tool_calls.setdefault(
                                call["index"],
                                {
                                    "id": "",
                                    "type": "function",
                                    "function": {"name": "", "arguments": ""},
                                },
                            )
                            entry["id"] += call.get("id") or ""
                            for key in ("name", "arguments"):
                                entry["function"][key] += (
                                    call.get("function") or {}
                                ).get(key) or ""
            if not stream_finished:
                raise RuntimeError("Поток ответа прервался.")
            if not tool_calls:
                if not "".join(answer_fragments).strip():
                    raise RuntimeError("Модель вернула пустой ответ.")
                yield {
                    "type": "complete",
                    "usage": usage_totals,
                    "cacheable": stopped and not tool_failed,
                }
                return
            if (
                len(tool_calls) > MAX_TOOL_CALLS - tool_call_count
                or round_index == MAX_ROUNDS - 1
            ):
                raise RuntimeError("Рок исчерпал лимит инструментов для этого вопроса.")
            if answer_fragments:
                yield {"type": "reset"}
            messages.append(
                {
                    "role": "assistant",
                    "content": "".join(answer_fragments) or None,
                    "tool_calls": list(tool_calls.values()),
                }
            )
            for entry in tool_calls.values():
                tool_call_count += 1
                name = entry["function"]["name"]
                yield {"type": "tool", "name": name}
                try:
                    args = json.loads(entry["function"]["arguments"] or "{}")
                    result = await call_tool(server, name, args, audit_home=audit_home)
                    data = result.structured_content
                    if name == "search_material" and isinstance(data, dict):
                        materials = data.get("results", [])
                        sources = source_links(materials)
                        if sources:
                            yield {"type": "sources", "items": sources}
                        data = {"results": teaching_excerpts(materials)}
                    data = clean_evidence(data)
                    if isinstance(data, dict) and data.get("variants"):
                        yield {"type": "variants", "items": data["variants"]}
                        data = {
                            key: value
                            for key, value in data.items()
                            if key != "variants"
                        }
                    content = payload(data)
                    if len(content) > 9000:
                        tool_failed = True
                        content = payload(
                            {
                                "error": "Результат слишком большой. Запроси меньший диапазон."
                            }
                        )
                except (ToolError, ValueError, TypeError) as exc:
                    tool_failed = True
                    cause = exc.__cause__
                    content = payload(
                        {
                            "error": clean_evidence(
                                str(
                                    cause
                                    if isinstance(cause, (ValueError, RuntimeError))
                                    else exc
                                )[:220]
                            )
                        }
                    )
                messages.append(
                    {"role": "tool", "tool_call_id": entry["id"], "content": content}
                )
    raise RuntimeError("Рок исчерпал лимит шагов для этого вопроса.")
