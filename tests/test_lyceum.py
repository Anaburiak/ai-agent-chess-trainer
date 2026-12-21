"""Учебный стол: корпус, два агента, память только после согласия, журнал без секретов."""

import asyncio
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.lyceum.agents import run_pair
from src.lyceum.corpus import documents, load_pages, search
from src.lyceum.dialogs import append_turn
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
    dialog = __import__("src.lyceum.dialogs", fromlist=["create_dialog"]).create_dialog(
        home
    )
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


def test_recall_in_new_dialog_uses_only_confirmed_memory(tmp_path, monkeypatch):
    monkeypatch.setattr("src.lyceum.agents.configured_trainer", lambda: None)
    home = Home(tmp_path)
    app = FastAPI()
    app.include_router(create_lyceum_router(home))
    with TestClient(app) as client:
        dialog = client.post("/api/study/dialogs").json()["id"]
        pending = client.post(
            f"/api/study/dialogs/{dialog}/ask",
            json={"question": "Запомни, что я играю защиту Каро-Канн"},
        ).json()["pending"]
        second = client.post("/api/study/dialogs").json()["id"]
        url = f"/api/study/dialogs/{second}/ask"
        body = {"question": "Какой дебют я играю?"}
        assert "нет сохранённых" in client.post(url, json=body).json()["answer"]
        client.post(f"/api/study/actions/{pending['id']}", json={"accept": True})

        def unexpected(*args, **kwargs):
            raise AssertionError("Recall must not call a model")

        monkeypatch.setattr("src.lyceum.agents.complete", unexpected)
        reply = client.post(url, json=body).json()
        assert "Каро-Канн" in reply["answer"]
        assert not reply["sources"] and reply["pending"] is None
        assert (
            "Каро-Канн"
            in client.post(url, json={"question": "Что ты запомнил обо мне?"}).json()[
                "answer"
            ]
        )
        fact_id = client.get("/api/study/memory").json()["facts"][0]["id"]
        client.delete(f"/api/study/memory/{fact_id}?confirmed=true")
        assert "нет сохранённых" in client.post(url, json=body).json()["answer"]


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
        json={"question": "Что такое вилка?"},
    )
    client.post(
        f"/api/study/dialogs/{dialog['id']}/ask",
        json={"question": "Что такое вилка? api_key: AQVN-secret-value"},
    )
    log = home.audit_path.read_text(encoding="utf-8")
    assert "AQVN-secret-value" not in log
    assert "librarian" in log and "archivist" in log
    assert "security_judge" in log
    assert "AQVN-secret-value" not in home.dialogs_path.read_text(encoding="utf-8")
    assert '"prompt_tokens"' in log
    assert redact("api_key: AQVN-secret-value") != "api_key: AQVN-secret-value"


def test_study_answer_explains_the_topic_and_keeps_links_separate(
    tmp_path, monkeypatch
):
    async def summarize(system, user):
        return "Оппозиция помогает выиграть ключевое поле королём.", {
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }

    monkeypatch.setattr("src.lyceum.agents.complete", summarize)
    app = FastAPI()
    home = Home(tmp_path)
    app.include_router(create_lyceum_router(home))
    client = TestClient(app)
    dialog = client.post("/api/study/dialogs").json()
    path = f"/api/study/dialogs/{dialog['id']}"
    turn = client.post(path + "/ask", json={"question": "Что такое оппозиция?"}).json()
    assert turn["answer"] == "Оппозиция помогает выиграть ключевое поле королём."
    assert turn["sources"][0]["url"] == "/api/study/page/ending#page-2"

    append_turn(
        home,
        dialog["id"],
        {
            "question": "Что такое оппозиция?",
            "answer": "По учебнику.\nСтарый служебный шаблон",
            "sources": turn["sources"],
        },
    )
    restored = client.get(path).json()["messages"][-1]
    assert "Оппозиция" in restored["answer"]
    assert "/api/" not in restored["answer"]
    assert restored["sources"] == turn["sources"]


def test_rename_and_delete_dialog(tmp_path, monkeypatch):
    monkeypatch.setattr("src.lyceum.agents.configured_trainer", lambda: None)
    home = Home(tmp_path)
    app = FastAPI()
    app.include_router(create_lyceum_router(home))
    with TestClient(app) as client:
        first = client.post("/api/study/dialogs").json()
        second = client.post("/api/study/dialogs").json()
        path = f"/api/study/dialogs/{first['id']}"
        assert client.patch(path, json={"title": "   "}).status_code == 400
        assert client.patch(path, json={"title": "x" * 81}).status_code == 422
        assert client.patch(path, json={"title": "Новый диалог"}).status_code == 200
        assert (
            client.post(
                path + "/ask", json={"question": "Что такое вилка?"}
            ).status_code
            == 200
        )
        assert client.get(path).json()["title"] == "Новый диалог"
        assert (
            client.patch(path, json={"title": "  Разбор   тактики  "}).json()["title"]
            == "Разбор тактики"
        )
        assert client.delete(path).status_code == 403
        assert client.get(path).json()["messages"]
        assert (home.exchange / first["id"] / "coach.md").is_file()

    restarted = FastAPI()
    restarted.include_router(create_lyceum_router(Home(tmp_path)))
    with TestClient(restarted) as client:
        assert client.get(path).json()["title"] == "Разбор тактики"
        assert client.delete(path, params={"confirmed": True}).status_code == 200
        assert client.get(path).status_code == 404
        assert client.get(f"/api/study/dialogs/{second['id']}").status_code == 200
        assert not (home.exchange / first["id"]).exists()
