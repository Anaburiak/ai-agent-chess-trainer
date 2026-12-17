"""Serialize a saved mainline with comments from its Stockfish report."""

import chess
import chess.pgn

from src.analyzer.review import key_moments

METADATA_TAGS = {
    "event": "Event",
    "date": "Date",
    "white": "White",
    "black": "Black",
    "result": "Result",
    "white_elo": "WhiteElo",
    "black_elo": "BlackElo",
    "eco": "ECO",
    "source": "Source",
    "time_control": "TimeControl",
}


class PgnExporter(chess.pgn.StringExporter):
    def visit_header(self, tagname: str, tagvalue: str) -> None:
        escaped = (
            " ".join(tagvalue.splitlines()).replace("\\", "\\\\").replace('"', '\\"')
        )
        super().visit_header(tagname, escaped)


def score_text(score: dict) -> str:
    if score["cp"] is not None:
        return f"{score['cp'] / 100:+.2f}"
    side = "белых" if score["mate_winning"] else "чёрных"
    distance = abs(score["mate"])
    return f"мат в {distance} за {side}" if distance else f"мат на доске за {side}"


def move_comment(row: dict, labels: list[str]) -> str:
    before = row["before"]["lines"][0]
    after = row["after"]["lines"][0]
    assessment = row.get("quality_label") or row["classification"]
    parts = [
        "Stockfish — " + ", ".join(labels) + ".",
        f"Класс хода — {assessment}.",
        f"Оценка за белых — {score_text(before['white'])} → {score_text(after['white'])}.",
    ]
    if row["cpl"] is not None and row["cpl"] > 0:
        parts.append(f"Потеря сделавшего ход — {row['cpl']} cp.")
    if row.get("best_move_uci") and row["best_move_uci"] != row["uci"]:
        line = " ".join(before["pv_san"][:5])
        parts.append(f"Лучше было сыграть {row['best_move_san']}. Вариант — {line}.")
    return " ".join(parts)


def annotated_pgn(game: dict, rows: list[dict]) -> str:
    pgn = chess.pgn.Game()
    pgn.setup(chess.Board(game["initial_fen"]))
    for key, tag in METADATA_TAGS.items():
        value = game["metadata"].get(key)
        if value is not None:
            pgn.headers[tag] = str(value)
    moments = key_moments(rows)
    comments = {
        row["ply"]: move_comment(row, moments[row["ply"]])
        for row in rows
        if row["ply"] in moments
    }

    pgn.comment = game["metadata"].get("initial_comment") or ""
    node = pgn
    for move in game["moves"]:
        node = node.add_variation(chess.Move.from_uci(move["uci"]))
        node.comment = " ".join(
            filter(None, (move.get("comment"), comments.get(move["ply"])))
        )
        if move.get("clock_seconds") is not None and node.clock() is None:
            node.set_clock(move["clock_seconds"])
    return pgn.accept(PgnExporter(variations=False)) + "\n"
