"""HTTP учебного стола. Согласие проверяется здесь, до записи в память."""

from __future__ import annotations

import html
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.lyceum.agents import run_pair
from src.lyceum.audit import record
from src.lyceum.corpus import documents, load_pages
from src.lyceum.dialogs import (
    append_turn,
    create_dialog,
    delete_dialog,
    get_dialog,
    list_dialogs,
)
from src.lyceum.memory import confirm, delete_fact, facts, pending, update_fact
from src.lyceum.store import Home

_home = Home()


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class Decision(BaseModel):
    accept: bool


class FactEdit(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    confirmed: bool = False


def create_lyceum_router(home: Home | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/study")
    store = home or _home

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

    @router.get("/dialogs/{dialog_id}")
    def one_dialog(dialog_id: str):
        try:
            return get_dialog(store, dialog_id)
        except KeyError as exc:
            fail(exc, 404)

    @router.delete("/dialogs/{dialog_id}")
    def remove_dialog(dialog_id: str):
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
        try:
            result = await run_pair(store, dialog_id, body.question.strip())
        except RuntimeError as exc:
            fail(exc, 503)
        except ValueError as exc:
            fail(exc, 400)
        turn = {
            "question": body.question.strip(),
            "answer": result["answer"],
            "sources": result["sources"],
            "pending": result["pending"],
        }
        append_turn(store, dialog_id, turn)
        return turn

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
            "<!DOCTYPE html><html lang='ru'><meta charset='utf-8'>",
            f"<title>{html.escape(rows[0].document)}</title>",
            "<body style='font:16px/1.5 sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem'>",
            f"<h1>{html.escape(rows[0].document)}</h1>",
        ]
        for item in rows:
            body.append(f"<h2 id='{html.escape(item.anchor)}'>{html.escape(item.heading)}</h2>")
            body.append(f"<p>Страница {item.number}</p>")
            for paragraph in item.text.split("\n\n"):
                body.append(f"<p>{html.escape(paragraph)}</p>")
        body.append("</body></html>")
        return "".join(body)

    return router


def studio_root() -> Path:
    return _home.root
