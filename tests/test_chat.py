import json

import chess
import httpx
import pytest
from fastapi.testclient import TestClient

from src.api import create_app
from src.yandex_trainer import YandexTrainer


def sse(*packets):
    return (
        "".join("data: " + json.dumps(packet) + "\n\n" for packet in packets)
        + "data: [DONE]\n\n"
    )


def test_tool_calls_context_and_separate_dialogs(tmp_path, monkeypatch):
    queries = []
    real_client = httpx.AsyncClient

    def upstream(req):
        body = json.loads(req.content)
        queries.append(body)
        tools = [m for m in body["messages"] if m["role"] == "tool"]
        if not tools:
            result = [
                {
                    "index": 0,
                    "id": "a",
                    "function": {"name": "get_position", "arguments": '{"ply":1}'},
                },
                {
                    "index": 1,
                    "id": "b",
                    "function": {
                        "name": "validate_variation",
                        "arguments": '{"ply":1,"moves":["Qd5"]}',
                    },
                },
            ]
            return httpx.Response(
                200,
                text=sse(
                    {
                        "choices": [
                            {
                                "delta": {"tool_calls": result},
                                "finish_reason": "tool_calls",
                            }
                        ]
                    }
                ),
            )
        assert json.loads(tools[0]["content"])["turn"] == "black"
        assert json.loads(tools[1]["content"])["error"]
        return httpx.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"content": "Ход "}}]},
                {
                    "choices": [
                        {"delta": {"content": "нелегален."}, "finish_reason": "stop"}
                    ]
                },
                {
                    "choices": [],
                    "usage": {"prompt_tokens": 70, "completion_tokens": 12},
                },
            ),
        )

    monkeypatch.setattr(
        "src.chat_agent.httpx.AsyncClient",
        lambda **kw: real_client(**kw, transport=httpx.MockTransport(upstream)),
    )
    provider = YandexTrainer("fixture", "folder", "fixture")
    app = create_app(tmp_path / "chat.db", trainer=provider)
    with TestClient(app) as client:
        game = client.get("/api/games").json()[0]["game_id"]
        url = f"/api/games/{game}/chat"
        response = client.post(url, json={"question": "Проверь ход.", "ply": 1})
        assert response.status_code == 200
        events = [json.loads(line) for line in response.text.splitlines()]
        assert [x["type"] for x in events] == [
            "tool",
            "tool",
            "delta",
            "delta",
            "complete",
        ]
        assert events[-1]["turn"]["usage"]["prompt_tokens"] == 70
        assert client.get(url).json()["messages"][0]["answer"] == "Ход нелегален."
        response = client.post(url, json={"question": "А почему?", "ply": 2})
        assert json.loads(response.text.splitlines()[-1])["type"] == "complete"
        assert json.loads(queries[2]["messages"][-3]["content"])["ply"] == 1
        imported = client.post(
            "/api/games",
            content="1. e4 *",
            headers={"Content-Type": "application/x-chess-pgn"},
        ).json()["ids"][0]
        assert client.get(f"/api/games/{imported}/chat").json() == {"messages": []}
        assert (
            client.post(
                url, json={"question": "X", "ply": 2, "fen": chess.STARTING_FEN}
            ).status_code
            == 409
        )
        assert client.delete(url).json() == {"messages": []}
        assert client.get(url).json() == {"messages": []}


@pytest.mark.parametrize("code", [429, 503])
def test_upstream_error_does_not_save_history(tmp_path, monkeypatch, code):
    original = httpx.AsyncClient
    monkeypatch.setattr(
        "src.chat_agent.httpx.AsyncClient",
        lambda **kw: original(
            **kw, transport=httpx.MockTransport(lambda req: httpx.Response(code))
        ),
    )
    with TestClient(
        create_app(tmp_path / "empty.db", trainer=YandexTrainer("x", "y", "z"))
    ) as client:
        game = client.get("/api/games").json()[0]["game_id"]
        url = f"/api/games/{game}/chat"
        response = client.post(url, json={"question": "Привет", "ply": 0})
        assert json.loads(response.text)["type"] == "error"
        assert client.get(url).json() == {"messages": []}
