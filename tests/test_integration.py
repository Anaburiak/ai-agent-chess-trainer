import asyncio
import io
import os
import sys
import time

import chess
import chess.pgn
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src.analyzer.stockfish import engine_binary, profile
from src.api import create_app
from src.parser.pgn_parser import parse_pgn
from src.service import Library
from src.trainer import Exercise, Lesson


def require_engine():
    try:
        engine_binary()
    except RuntimeError as exc:
        pytest.skip(str(exc))


def test_api_storage(tmp_path):
    path = tmp_path / "local.db"
    with TestClient(create_app(path)) as client:
        demo = client.get("/api/games").json()[0]
        assert demo["demo"] and demo["plies"] == 82
        for asset in ("/", "/style.css", "/app.js", "/board.js"):
            response = client.get(asset)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-cache"
            cached = client.get(
                asset, headers={"If-None-Match": response.headers["etag"]}
            )
            assert (
                cached.status_code == 304
                and cached.headers["cache-control"] == "no-cache"
            )
        assert client.post("/api/games", content=b"x").status_code == 415
        header = {"Content-Type": "application/x-chess-pgn"}
        assert (
            client.post("/api/games", content=b"x" * 512001, headers=header).status_code
            == 413
        )
        mixed = client.post(
            "/api/games", content="1. e4 *\n\n1. e4 junk *", headers=header
        ).json()
        id = mixed["ids"][0]
        assert (
            mixed["errors"]
            and client.get("/api/games/" + id).json()["moves"][0]["san"] == "e4"
        )
        delete_url = "/api/games/" + demo["game_id"]
        assert client.delete(delete_url).status_code == 403
        assert client.delete(delete_url, params={"confirmed": True}).is_success
    with TestClient(create_app(path)) as client:
        assert [x["game_id"] for x in client.get("/api/games").json()] == [id]


class TeachingFixture:
    def explain(self, evidence, question):
        assert evidence["schema_version"] == 1 and evidence["move"]["before"]["lines"]
        assert evidence["metadata"]["white"] == "?" and question == "Почему?"
        return Lesson(
            explanation="Учебный пример",
            exercise=Exercise(
                fen=chess.STARTING_FEN, question="Найдите ход", expected=["e4"]
            ),
        )


def test_job_and_trainer(tmp_path, monkeypatch):
    require_engine()
    path = tmp_path / "local.db"
    with TestClient(create_app(path, TeachingFixture())) as client:
        id = client.post(
            "/api/games",
            content="1. e4 e5 *",
            headers={"Content-Type": "application/x-chess-pgn"},
        ).json()["ids"][0]
        url = "/api/games/" + id + "/analysis"
        assert client.post(url).json()["status"] == "running"
        assert client.post(url).json()["status"] in ("running", "complete")
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            result = client.get(url).json()
            if result["status"] != "running":
                break
            time.sleep(0.05)
        assert result["status"] == "complete" and len(result["moves"]) == 2
        lesson = client.post(
            "/api/games/" + id + "/trainer/1", json={"question": "Почему?"}
        ).json()["lesson"]
        assert lesson["exercise"]["question"] and "expected" not in lesson["exercise"]
        assert client.get(url + "?mode=deep").json()["status"] == "idle"
    with TestClient(create_app(path)) as client:
        assert client.post(url).json()["status"] == "complete"
        monkeypatch.setenv("STOCKFISH_PATH", "missing-engine-xyz")
        assert client.get(url).json() == result
        assert client.post(url + "?mode=deep").status_code == 503


def test_annotated_pgn_exports_the_same_key_moves_as_the_review(tmp_path):
    require_engine()
    initial_fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    pgn = rf'''
[Event "Экспорт"]
[White "Иван \"Тренер\""]
[Black "Анна"]
[Result "1-0"]
[SetUp "1"]
[FEN "{initial_fen}"]

1... e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0
'''
    with TestClient(create_app(tmp_path / "export.db")) as client:
        imported = client.post(
            "/api/games",
            content=pgn,
            headers={"Content-Type": "application/x-chess-pgn"},
        ).json()
        assert not imported["errors"]
        game_id = imported["ids"][0]
        base = f"/api/games/{game_id}"
        assert client.get(f"{base}/export.pgn").status_code == 409
        client.post(f"{base}/analysis").raise_for_status()
        for _ in range(150):
            report = client.get(f"{base}/analysis").json()
            if report["status"] != "running":
                break
            time.sleep(0.05)
        assert report["status"] == "complete", report
        assert client.get(f"{base}/export.pgn?mode=deep").status_code == 409
        export = client.get(f"{base}/export.pgn").raise_for_status()
        assert export.headers["content-disposition"].endswith(f'{game_id}.pgn"')
        assert (
            export.headers["content-type"] == "application/x-chess-pgn; charset=utf-8"
        )
        game = chess.pgn.read_game(io.StringIO(export.text))
        assert not game.errors
        assert game.board().fen() == initial_fen and game.headers["Result"] == "1-0"
        assert [move.uci() for move in game.mainline_moves()] == [
            row["uci"] for row in report["moves"]
        ]
        comments = {
            str(ply): node.comment
            for ply, node in enumerate(game.mainline(), 1)
            if node.comment
        }
        assert comments.keys() == report["key_moments"].keys()
        assert all("Stockfish" in comment for comment in comments.values())
        blunder = next(
            str(row["ply"]) for row in report["moves"] if row["san"] == "Nf6"
        )
        assert "Лучше было сыграть" in comments[blunder]
        round_trip = parse_pgn(export.text)
        assert not round_trip["errors"]
        assert round_trip["games"][0]["metadata"]["white"] == 'Иван "Тренер"'


def test_cache(tmp_path, monkeypatch):
    require_engine()
    library = Library(tmp_path / "local.db")
    board = chess.Board()
    first = library.inspect(board, profile())

    def unexpected(*args):
        raise AssertionError("Cache miss")

    monkeypatch.setattr("src.service.engine_session", unexpected)
    assert library.inspect(board, profile()) == first
    with pytest.raises(AssertionError):
        library.inspect(board, profile("deep"))
    for san in ["Nf3", "Nf6", "Ng1", "Ng8"]:
        board.push_san(san)
    with pytest.raises(AssertionError):
        library.inspect(board, profile())


def test_stdio_client(tmp_path):
    async def session():
        env = {**os.environ, "CHESS_DB": str(tmp_path / "mcp.db")}
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "src.mcp_server"], env=env
        )
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            tools = (await client.list_tools()).tools
            names = {t.name for t in tools}

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.is_error, (name, result.content)
                return result.structured_content

            parsed = await call("parse_pgn", text="1. f3 e5 2. g4 Qh4# 0-1")
            id = parsed["games"][0]["game_id"]
            assert (await call("get_game_metadata", game_id=id))["result"] == "0-1"
            assert len((await call("get_game_moves", game_id=id))["moves"]) == 4
            assert (await call("get_position", game_id=id, ply=0))[
                "fen"
            ] == chess.STARTING_FEN
            assert (
                await call("validate_variation", fen=chess.STARTING_FEN, moves=["e4"])
            )["uci"] == ["e2e4"]
            assert (
                await call(
                    "check_exercise_solution",
                    fen=chess.STARTING_FEN,
                    answer=["e4"],
                    expected=["e2e4"],
                )
            )["correct"]
            assert (
                await client.call_tool("get_position", {"game_id": id, "ply": -1})
            ).is_error
            assert len(names) == 9
            if os.getenv("STOCKFISH_PATH") or __import__("shutil").which("stockfish"):
                assert (await call("analyze_position", fen=chess.STARTING_FEN))["lines"]
                assert (await call("analyze_move", game_id=id, ply=4))["after"][
                    "terminal"
                ] == "CHECKMATE"
                assert len((await call("analyze_game", game_id=id))["moves"]) == 4

    asyncio.run(session())
