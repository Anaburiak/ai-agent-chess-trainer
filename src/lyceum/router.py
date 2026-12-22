"""HTTP учебного стола. Согласие проверяется здесь, до записи в память."""

from __future__ import annotations

import html
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.lyceum.agents import answer_from_pages, run_pair
from src.lyceum.audit import record
from src.lyceum.corpus import documents, is_teaching_page, load_pages
from src.lyceum.dialogs import (
    append_turn,
    create_dialog,
    delete_dialog,
    get_dialog,
    list_dialogs,
    rename_dialog,
)
from src.lyceum.memory import confirm, delete_fact, facts, pending, update_fact
from src.lyceum.store import Home, redact
from src.security_judge import SecurityJudge

_home = Home()


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class DialogTitle(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class Decision(BaseModel):
    accept: bool


class FactEdit(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    confirmed: bool = False


def create_lyceum_router(home: Home | None = None, *, judge_provider=None) -> APIRouter:
    router = APIRouter(prefix="/api/study")
    store = home or _home
    active_dialogs: set[str] = set()
    judge = SecurityJudge()

    def fail(exc: Exception, status: int) -> None:
        record(
            store,
            agent="http",
            event="error",
            status="error",
            error=str(exc),
        )
        raise HTTPException(status, str(exc)) from exc

    @router.get("/corpus")
    def corpus():
        rows = documents()
        return {
            "documents": rows,
            "document_count": len(rows),
            "page_count": sum(row["pages"] for row in rows),
        }

    @router.get("/dialogs")
    def dialogs():
        return {"dialogs": list_dialogs(store)}

    @router.post("/dialogs")
    def new_dialog():
        dialog = create_dialog(store)
        record(store, agent="http", event="new_dialog")
        return dialog

    def readable_dialog(dialog):
        messages = dialog["messages"]
        if not any(turn["answer"].startswith("По учебнику.\n") for turn in messages):
            return dialog
        pages = {page.url: page for page in load_pages() if is_teaching_page(page)}
        updated = []
        for turn in messages:
            if turn["answer"].startswith("По учебнику.\n"):
                matched = [
                    pages[source["url"]]
                    for source in turn.get("sources", [])
                    if source.get("url") in pages
                ]
                turn = {
                    **turn,
                    "answer": answer_from_pages(matched),
                    "sources": [
                        {"title": f"{page.document}. {page.heading}", "url": page.url}
                        for page in matched
                    ],
                }
            updated.append(turn)
        return {**dialog, "messages": updated}

    @router.get("/dialogs/{dialog_id}")
    def one_dialog(dialog_id: str):
        try:
            return readable_dialog(get_dialog(store, dialog_id))
        except KeyError as exc:
            fail(exc, 404)

    @router.patch("/dialogs/{dialog_id}")
    def edit_dialog_title(dialog_id: str, body: DialogTitle):
        try:
            dialog = rename_dialog(store, dialog_id, body.title)
        except KeyError as exc:
            fail(exc, 404)
        except ValueError as exc:
            fail(exc, 400)
        record(store, agent="http", event="rename_dialog")
        return {"id": dialog["id"], "title": dialog["title"]}

    @router.delete("/dialogs/{dialog_id}")
    async def remove_dialog(dialog_id: str, confirmed: bool = False):
        if not confirmed:
            fail(ValueError("Подтверди удаление диалога."), 403)
        if dialog_id in active_dialogs:
            raise HTTPException(409, "Дождись ответа Рока, прежде чем удалять диалог.")
        try:
            delete_dialog(store, dialog_id)
        except KeyError as exc:
            fail(exc, 404)
        record(store, agent="http", event="delete_dialog")
        return {"ok": True}

    @router.post("/dialogs/{dialog_id}/ask")
    async def ask(dialog_id: str, body: Ask):
        try:
            get_dialog(store, dialog_id)
        except KeyError as exc:
            fail(exc, 404)
        if dialog_id in active_dialogs:
            raise HTTPException(409, "Рок уже отвечает в этом диалоге.")
        active_dialogs.add(dialog_id)
        try:
            result = await run_pair(
                store,
                dialog_id,
                body.question.strip(),
                judge=judge,
                judge_provider=judge_provider,
            )
            turn = {
                "question": redact(body.question.strip(), 2000),
                "answer": result["answer"],
                "sources": result["sources"],
                "pending": result["pending"],
            }
            append_turn(store, dialog_id, turn)
            return turn
        except RuntimeError as exc:
            fail(exc, 503)
        except ValueError as exc:
            fail(exc, 400)
        finally:
            active_dialogs.discard(dialog_id)

    @router.get("/memory")
    def memory():
        return {"facts": facts(store), "pending": pending(store)}

    @router.post("/memory/{fact_id}")
    def edit_fact(fact_id: str, body: FactEdit):
        if not body.confirmed:
            fail(ValueError("Запись отклонена: нет подтверждения."), 403)
        try:
            saved = update_fact(store, fact_id, body.text)
        except ValueError as exc:
            fail(exc, 400)
        record(store, agent="http", event="edit_fact")
        return saved

    @router.delete("/memory/{fact_id}")
    def remove_fact(fact_id: str, confirmed: bool = False):
        if not confirmed:
            fail(ValueError("Удаление отклонено: нет подтверждения."), 403)
        try:
            delete_fact(store, fact_id)
        except ValueError as exc:
            fail(exc, 404)
        record(store, agent="http", event="delete_fact")
        return {"ok": True}

    @router.post("/actions/{action_id}")
    def decide(action_id: str, body: Decision):
        try:
            result = confirm(store, action_id, body.accept)
        except ValueError as exc:
            fail(exc, 404)
        record(
            store,
            agent="http",
            event="confirm",
            detail="accept" if body.accept else "reject",
        )
        return result

    @router.get("/page/{slug}", response_class=HTMLResponse)
    def page(slug: str):
        rows = [item for item in load_pages() if item.slug == slug]
        if not rows:
            raise HTTPException(404, "Нет такого документа.")
        body = [
            "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'>",
            "<meta name='viewport' content='width=device-width, initial-scale=1'>",
            f"<title>{html.escape(rows[0].document)}</title>",
            "<link rel='icon' type='image/png' sizes='64x64' href='/favicon.png'>",
            "<link rel='stylesheet' href='/style.css'></head><body>",
            "<article class='study-source-page'>",
            "<a href='/#studyDesk'>← Учебный стол</a>",
            f"<h1>{html.escape(rows[0].document)}</h1>",
        ]
        for item in rows:
            body.append(
                f"<section aria-labelledby='{html.escape(item.anchor)}'>"
                f"<h2 id='{html.escape(item.anchor)}'>{html.escape(item.heading)}</h2>"
            )
            body.append(f"<small>Страница {item.number}</small>")
            for paragraph in item.text.split("\n\n"):
                body.append(f"<p>{html.escape(paragraph)}</p>")
            body.append("</section>")
        body.append("</article></body></html>")
        return "".join(body)

    return router


def studio_root() -> Path:
    return _home.root
