"""Run frozen development and holdout prefixes against a fresh UCI process."""

import json
import statistics
import tempfile
import time
from pathlib import Path

import chess
import chess.engine

from src.analyzer.stockfish import Settings, engine_session
from src.service import Library


def run():
    cases = json.loads(
        Path(__file__).with_name("cases.json").read_text(encoding="utf-8")
    )
    settings = Settings(depth=6, seconds=2, threads=1, hash_mb=16)
    with tempfile.TemporaryDirectory() as directory:
        for split, lines in cases.items():
            library = Library(Path(directory) / f"{split}.db")
            timings = []
            hits = []
            deviations = []
            for line in lines.values():
                board = chess.Board()
                for san in line.split():
                    board.push_san(san)
                    start = time.perf_counter()
                    result = library.inspect(board, settings)
                    timings.append(time.perf_counter() - start)
                    start = time.perf_counter()
                    assert library.inspect(board, settings) == result
                    hits.append(time.perf_counter() - start)
                    item = result["lines"][0]
                    copy = board.copy()
                    for uci, notation in zip(
                        item["pv_uci"], item["pv_san"], strict=True
                    ):
                        assert copy.push_san(notation).uci() == uci
                    with engine_session(settings) as engine:
                        ref = engine.analyse(board, chess.engine.Limit(depth=6, time=2))
                    score = ref["score"].white()
                    assert item["white"]["mate"] == score.mate()
                    if score.score() is not None:
                        diff = abs(item["white"]["cp"] - score.score())
                        deviations.append(diff)
                        assert diff <= 10
                        assert item["black"]["cp"] == -item["white"]["cp"]
                    if not board.is_game_over():
                        assert item["pv_uci"][0] == ref["pv"][0].uci()
            print(
                split,
                len(timings),
                result["engine"],
                "median cold/cache ms",
                round(1000 * statistics.median(timings), 2),
                round(1000 * statistics.median(hits), 2),
                "max cp delta",
                max(deviations),
            )


if __name__ == "__main__":
    run()
