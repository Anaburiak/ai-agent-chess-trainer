"""The game review finds patterns and uses the Study Desk's consent and memory."""

from fastapi.testclient import TestClient

from src.api import create_app
from src.lyceum.store import Home
from src.rag.search import KNOWLEDGE_DIR, StudySearch, WikibooksSearch, source_links
from src.service import Library


def test_review_links_and_consented_memory(tmp_path, monkeypatch):
    home = Home(tmp_path / "study")
    db = tmp_path / "games.db"
    position = {"lines": [{"white": {"cp": 0}, "pv_san": ["Nf3"], "pv_uci": ["g1f3"]}]}
    rows = [
        {
            "ply": ply,
            "move_number": (ply + 1) // 2,
            "san": san,
            "color": "white" if ply % 2 else "black",
            "classification": "Ошибка" if ply % 2 else "Хороший ход",
            "quality": "miss" if ply % 2 else "good",
            "quality_label": "Ошибка" if ply % 2 else "Хороший ход",
            "cpl": 130 if ply % 2 else 0,
            "before": position,
            "after": position,
            "best_move_san": "Nf3",
        }
        for ply, san in enumerate(("e4", "e5", "Nc3"), 1)
    ]
    monkeypatch.setattr(Library, "analyzed", lambda self, id, mode: rows)

    with TestClient(create_app(db, study_home=home)) as client:
        game_id = client.get("/api/games").json()[0]["game_id"]
        url = f"/api/games/{game_id}/study-review"
        white = client.get(url, params={"color": "white"}).json()
        assert white["habits"][0]["plies"] == [1, 3]
        assert client.get(url, params={"color": "black"}).json()["habits"] == []
        assert client.get(white["moments"][0]["source"]["url"]).status_code == 200
        assert (
            client.post(
                url, params={"color": "black"}, json={"code": "missed_chance"}
            ).status_code
            == 404
        )

        def propose():
            response = client.post(
                url, params={"color": "white"}, json={"code": "missed_chance"}
            )
            assert response.status_code == 200
            assert client.get("/api/study/memory").json()["facts"] == []
            return response.json()["id"]

        assert (
            client.post(
                f"/api/study/actions/{propose()}", json={"accept": False}
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/study/actions/{propose()}", json={"accept": True}
            ).status_code
            == 200
        )

    with TestClient(create_app(db, study_home=Home(home.root))) as client:
        imported = client.post(
            "/api/games",
            content="1. d4 d5 *",
            headers={"Content-Type": "application/x-chess-pgn"},
        ).json()["ids"][0]
        other_game = client.get(
            f"/api/games/{imported}/study-review?color=black"
        ).json()
        assert other_game["habits"] == []
        fact = other_game["remembered"][0]
        assert fact["habit"] == "missed_chance"
        route = f"/api/study/memory/{fact['id']}"
        assert client.delete(route).status_code == 403
        assert client.delete(route, params={"confirmed": True}).status_code == 200
        assert (
            client.get(f"/api/games/{imported}/study-review?color=black").json()[
                "remembered"
            ]
            == []
        )


def test_rok_can_link_to_new_textbook():
    search = StudySearch(WikibooksSearch(KNOWLEDGE_DIR))
    links = source_links(search.search("что такое оппозиция и ключевые поля"))
    assert any(link["url"] == "/api/study/page/ending#page-2" for link in links)
    assert source_links([{"url": "//example.com/api/study/page/ending#page-2"}]) == []
