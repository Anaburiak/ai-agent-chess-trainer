"""Turn saved Stockfish evidence into a study plan for the selected side."""

from collections import Counter
from dataclasses import dataclass

import chess

from src.analyzer.review import key_moments
from src.lyceum.corpus import search


@dataclass(frozen=True)
class Habit:
    label: str
    query: str
    practice: str


HABITS = {
    "allowed_mate": Habit(
        "Допускаю форсированный мат",
        "сначала угроза защита короля",
        "Перед ходом проверь все шахи соперника и найди ответ на самый опасный.",
    ),
    "missed_chance": Habit(
        "Упускаю выигрышные возможности",
        "шахи взятия угрозы кандидаты",
        "Перед выбором хода выпиши свои шахи, взятия и прямые угрозы.",
    ),
    "allows_capture": Habit(
        "Допускаю взятие фигуры с потерей оценки",
        "зевки и как их ловить",
        "После пробного хода проверь, какие твои фигуры соперник может взять.",
    ),
}
DEFAULT = Habit(
    "Сравнение кандидатов",
    "сравни свой ход с кандидатом",
    "Вернись к позиции до хода, назови два кандидата и сравни их с линией движка.",
)


def habit_for(row: dict) -> str | None:
    if row["classification"] == "Допущен мат":
        return "allowed_mate"
    if row.get("quality") == "miss":
        return "missed_chance"
    reply = row["after"]["lines"][0]["pv_uci"]
    if (row["cpl"] or 0) >= 51 and reply:
        board = chess.Board(row["fen_after"])
        move = board.parse_uci(reply[0])
        target = board.piece_at(move.to_square)
        if board.is_capture(move) and target and target.piece_type != chess.PAWN:
            return "allows_capture"
    return None


def is_review_mistake(row: dict, color: str) -> bool:
    if row["color"] != color:
        return False
    if row.get("best_move_san") == row["san"]:
        # Independent searches can change the evaluation even when the player chose
        # the engine's first move. That alone does not establish a mistake.
        return False
    return row.get("quality") in {"inaccuracy", "mistake", "blunder", "miss"}


def turning_points(rows: list[dict], color: str) -> list[int]:
    mistakes = [row for row in rows if is_review_mistake(row, color)]
    ranked = sorted(
        mistakes,
        key=lambda row: (
            row["classification"] in {"Допущен мат", "Пропущенный мат"},
            row["cpl"] or 0,
        ),
        reverse=True,
    )
    return sorted(row["ply"] for row in ranked[:5])


def study_review(rows: list[dict], color: str, *, plies=None, related=()) -> dict:
    key = key_moments(rows)
    habits = {row["ply"]: habit_for(row) for row in rows}
    selected = {
        row["ply"]: habits[row["ply"]] for row in rows if is_review_mistake(row, color)
    }
    counts = Counter(code for code in selected.values() if code)
    games_by_habit = Counter(counts.keys())
    for _, old_side, old_rows in related:
        old_counts = Counter(
            code
            for row in old_rows
            if is_review_mistake(row, old_side) and (code := habit_for(row))
        )
        counts.update(old_counts)
        games_by_habit.update(old_counts.keys())
    wanted = set(turning_points(rows, color) if plies is None else plies)
    moments = []
    for row in rows:
        if row["ply"] not in wanted or not is_review_mistake(row, color):
            continue
        habit = HABITS.get(habits.get(row["ply"]), DEFAULT)
        hit = next(iter(search(habit.query, limit=1)), None)
        moments.append(
            {
                "ply": row["ply"],
                "move": f"{row['move_number']}{'.' if row['color'] == 'white' else '…'} {row['san']}",
                "reason": " · ".join(key.get(row["ply"], [])) or row["quality_label"],
                "cpl": row["cpl"],
                "best": row["best_move_san"],
                "line": row["before"]["lines"][0]["pv_san"][:5],
                "reply": row["after"]["lines"][0]["pv_san"][:3],
                "practice": habit.practice,
                "theme": habit.label,
                "source": {"title": hit.heading, "url": hit.url} if hit else None,
            }
        )
    return {
        "side": color,
        "moments": moments,
        "habits": [
            {
                "code": code,
                "text": HABITS[code].label,
                "practice": HABITS[code].practice,
                "plies": [ply for ply, habit in selected.items() if habit == code],
                "occurrences": count,
                "games": games_by_habit[code],
            }
            for code, count in counts.most_common()
            if count >= 2
        ],
    }


def remembered_habits(facts: list[dict]) -> list[dict]:
    return [
        {
            "id": fact["id"],
            "habit": fact["habit"],
            "text": fact["text"],
            "practice": habit.practice,
        }
        for fact in facts
        if (habit := HABITS.get(fact.get("habit"))) is not None
    ]
