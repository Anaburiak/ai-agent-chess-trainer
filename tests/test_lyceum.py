"""Учебный стол: корпус, два агента, память только после согласия, журнал без секретов."""

import asyncio
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.lyceum.agents import run_pair
from src.lyceum.corpus import documents, load_pages, search
from src.lyceum.memory import facts
from src.lyceum.router import create_lyceum_router
from src.lyceum.store import Home, redact

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "knowledge" / "lyceum"


def test_corpus_covers_the_minimum():
    rows = documents(CORPUS)
    pages = load_pages(CORPUS)
    assert len(rows) >= 10
    assert len(pages) >= 50
    assert min(len(page.text) for page in pages) >= 900


def test_search_cites_a_section_or_says_nothing():
    found = search("что такое вилка коня", corpus_dir=CORPUS)
    assert found
    assert "вилк" in found[0].heading.casefold()
    assert found[0].url.startswith("/api/study/page/")
    assert search("рецепт борща и манная каша", corpus_dir=CORPUS) == []


def test_memory_is_written_only_after_consent(tmp_path, monkeypatch):
    monkeypatch.setattr("src.lyceum.agents.configured_trainer", lambda: None)
    home = Home(tmp_path)
    dialog = __import__("src.lyceum.dialogs", fromlist=["create_dialog"]).create_dialog(home)
    result = asyncio.run(run_pair(home, dialog["id"], "Запомни, что я играю Каро-Канн"))
    assert facts(home) == []
    assert result["pending"]["kind"] == "remember"
    client = TestClient(FastAPI())
    client.app.include_router(create_lyceum_router(home))
    rejected = client.post(
        f"/api/study/actions/{result['pending']['id']}",
        json={"accept": False},
    )
    assert rejected.status_code == 200
    assert facts(home) == []
    again = asyncio.run(run_pair(home, dialog["id"], "Запомни, что я играю Каро-Канн"))
    accepted = client.post(
        f"/api/study/actions/{again['pending']['id']}",
        json={"accept": True},
    )
    assert accepted.status_code == 200
    assert facts(Home(tmp_path))[0]["text"] == "я играю Каро-Канн"
    folder = home.exchange / dialog["id"]
    assert (folder / "librarian.md").exists()
    assert (folder / "archivist.md").exists()
    assert (folder / "coach.md").exists()


def test_edit_and_delete_require_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr("src.lyceum.agents.configured_trainer", lambda: None)
    home = Home(tmp_path)
    app = FastAPI()
    app.include_router(create_lyceum_router(home))
    client = TestClient(app)
    dialog = client.post("/api/study/dialogs").json()
    pending = client.post(
        f"/api/study/dialogs/{dialog['id']}/ask",
        json={"question": "Запомни, что мой дебют — Каро-Канн"},
    ).json()["pending"]
    client.post(f"/api/study/actions/{pending['id']}", json={"accept": True})
    fact_id = client.get("/api/study/memory").json()["facts"][0]["id"]
    blocked = client.post(
        f"/api/study/memory/{fact_id}",
        json={"text": "чужая правка", "confirmed": False},
    )
    assert blocked.status_code == 403
    assert "Каро-Канн" in client.get("/api/study/memory").json()["facts"][0]["text"]
    edited = client.post(
        f"/api/study/memory/{fact_id}",
        json={"text": "играю итальянскую партию", "confirmed": True},
    )
    assert edited.status_code == 200
    denied = client.delete(f"/api/study/memory/{fact_id}")
    assert denied.status_code == 403
    assert client.get("/api/study/memory").json()["facts"]
    removed = client.delete(f"/api/study/memory/{fact_id}?confirmed=true")
    assert removed.status_code == 200
    assert client.get("/api/study/memory").json()["facts"] == []


def test_unknown_question_has_no_invented_source(tmp_path, monkeypatch):
    monkeypatch.setattr("src.lyceum.agents.configured_trainer", lambda: None)
    home = Home(tmp_path)
    app = FastAPI()
    app.include_router(create_lyceum_router(home))
    client = TestClient(app)
    dialog = client.post("/api/study/dialogs").json()
    turn = client.post(
        f"/api/study/dialogs/{dialog['id']}/ask",
        json={"question": "Расскажи рецепт борща"},
    ).json()
    assert "нет данных" in turn["answer"]
    assert turn["sources"] == []


def test_audit_hides_secrets(tmp_path, monkeypatch):
    monkeypatch.setattr("src.lyceum.agents.configured_trainer", lambda: None)
    home = Home(tmp_path)
    app = FastAPI()
    app.include_router(create_lyceum_router(home))
    client = TestClient(app)
    dialog = client.post("/api/study/dialogs").json()
    client.post(
        f"/api/study/dialogs/{dialog['id']}/ask",
        json={"question": "Что такое вилка? api_key: AQVN-secret-value"},
    )
    log = home.audit_path.read_text(encoding="utf-8")
    assert "AQVN-secret-value" not in log
    assert "librarian" in log and "archivist" in log
    assert '"prompt_tokens"' in log
    assert redact("api_key: AQVN-secret-value") != "api_key: AQVN-secret-value"
