"""Run frozen move questions through the configured provider, on a disposable DB."""

import json
import sqlite3
import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api import create_app
from src.yandex_trainer import configured_trainer


def ask(client, game_id, session, question, ply):
    response = client.post(
        f"/api/games/{game_id}/chat",
        headers={"X-Chat-Session": session},
        json={"ply": ply, "question": question},
    )
    response.raise_for_status()
    final = json.loads(response.text.splitlines()[-1])
    if final["type"] != "complete":
        raise RuntimeError(final)
    return final["turn"]


def run(database):
    cases = json.loads(
        Path(__file__).with_name("move_purpose_cases.json").read_text(encoding="utf-8")
    )
    provider = configured_trainer()
    if provider is None:
        raise RuntimeError("Set the AI Studio credentials first")
    with tempfile.TemporaryDirectory() as directory:
        copy_path = Path(directory) / "evaluation.db"
        original, copy = sqlite3.connect(database), sqlite3.connect(copy_path)
        try:
            original.backup(copy)
        finally:
            copy.close()
            original.close()
        with TestClient(create_app(copy_path, trainer=provider)) as client:
            demo = next(
                game for game in client.get("/api/games").json() if game["demo"]
            )
            for case in cases:
                session = str(uuid4())
                game_id = demo["game_id"]
                if "pgn" in case:
                    pgn = case["pgn"]
                    if "fen" in case:
                        pgn = '[SetUp "1"]\n[FEN "' + case["fen"] + '"]\n\n' + pgn
                    imported = client.post(
                        "/api/games",
                        content=pgn,
                        headers={"Content-Type": "application/x-chess-pgn"},
                    )
                    imported.raise_for_status()
                    game_id = imported.json()["ids"][0]
                turn = ask(client, game_id, session, case["question"], case["ply"])
                report(case, turn)
                if case["id"] == "byrne":
                    followup = ask(
                        client,
                        game_id,
                        session,
                        "А чем грозило, если бы ферзь остался на месте?",
                        0,
                    )
                    report(
                        {"id": "byrne_followup", "expected": ["a3", "ладь", "Rxa3"]},
                        followup,
                    )


def report(case, turn):
    answer = turn["answer"].casefold()
    expected = case["expected"]
    print(
        json.dumps(
            {
                "id": case["id"],
                "keywords": [item for item in expected if item.casefold() in answer],
                "expected": expected,
                "answer": turn["answer"],
                "verified_threat_chain": turn.get("verified_threat_chain"),
                "discussed_move": turn["discussed_move"],
                "tools": turn["tools"],
                "usage": turn["usage"],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "database", type=Path, help="SQLite database containing the analyzed demo"
    )
    args = parser.parse_args()
    run(args.database.resolve(strict=True))
