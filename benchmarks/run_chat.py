"""Run frozen chat prompts against a local app on a disposable database."""

import argparse
import json
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Local disposable server URL")
    parser.add_argument("--split", choices=("development", "holdout"), required=True)
    args = parser.parse_args()
    cases = json.loads(
        Path(__file__).with_name("chat_dialogs.json").read_text(encoding="utf-8")
    )
    with httpx.Client(base_url=args.url, timeout=100, trust_env=False) as client:
        game = next(game for game in client.get("/api/games").json() if game["demo"])
        url = f"/api/games/{game['game_id']}/chat"
        for case in cases[args.split]:
            client.delete(url).raise_for_status()
            for ply, question in zip(case["plies"], case["questions"], strict=True):
                with client.stream(
                    "POST", url, json={"ply": ply, "question": question}
                ) as response:
                    response.raise_for_status()
                    for event in map(json.loads, filter(None, response.iter_lines())):
                        if event["type"] in ("complete", "error"):
                            print(
                                json.dumps(
                                    {"case": case["id"], "question": question, **event},
                                    ensure_ascii=False,
                                ),
                                flush=True,
                            )


if __name__ == "__main__":
    main()
