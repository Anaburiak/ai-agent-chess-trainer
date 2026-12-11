"""Урок по одному ходу: цитата из учебника, ссылка и одно упражнение.

Модель здесь ничего не выбирает. Фрагмент берёт поиск, ссылка лежит в фрагменте,
ответ упражнения записан заранее или взят из уже посчитанного Stockfish.
Так ссылка не может оказаться выдуманной.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from src.rag.retrieve import (
    Hit,
    build_query,
    line_with_played_move,
    opening_topic,
    topic_from_question,
)
from src.rag.search import WikibooksSearch
from src.service import variation
from src.trainer import Exercise, Lesson
from src.yandex_trainer import CHESS_ONLY_REPLY

RECOMMENDATIONS = {
    "caro_kann": "После d5 проверь, готова ли пешка c забрать, если белые бьют на d5.",
    "fork": "Перед своим ходом посмотри, не бьёт ли одна фигура две цели сразу.",
    "pin": "Если фигура связана, проверь, можно ли ударить по ней ещё раз.",
    "skewer": "Посмотри, не стоит ли более ценная фигура впереди менее ценной на одной линии.",
    "discovery": "Посмотри, не откроется ли удар дальней фигуры, если уйти с её линии.",
    "double_check": "На двойной шах отвечают только ходом короля.",
    "sacrifice": "Жертва имеет смысл, только если виден ответный выигрыш или мат.",
    "zwischenzug": "Перед автоматическим взятием проверь, нет ли хода с более срочной угрозой.",
    "removing_defender": "Найди фигуру, которая держит цель, и посмотри, можно ли её убрать.",
    "battery": "Поставь тяжёлые фигуры на одну линию, ферзя обычно за ладьями.",
    "exchange": "Меняйся, только если размен улучшает пешки, короля или материал.",
    "guarding": "Перед взятием посчитай, защищена ли твоя фигура.",
}


def _load_json(path: Path, fallback):
    if not path.is_file():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def _color_name(color: str | None) -> str:
    if color == "white":
        return "Белые"
    if color == "black":
        return "Чёрные"
    return "Игрок"


def _prefer_hit(hits: list[Hit], topic: str | None) -> Hit | None:
    """Косинус на коротком абзаце выше, чем на длинном определении.

    Если ходы уже назвали дебют, цитируем раздел, в заголовке которого он назван,
    а не самый короткий соседний абзац вроде History.
    """
    if not hits:
        return None
    pool = [hit for hit in hits if hit.topic == topic] if topic else []
    if not pool:
        pool = list(hits)
    if topic == "caro_kann":
        named = [hit for hit in pool if "caro" in hit.heading.lower()]
        if named:
            return named[0]
    return pool[0]


def _engine_exercise(move: dict) -> Exercise | None:
    """Упражнение в позиции хода. Ответ — ход, который уже вернул движок."""
    played = move.get("san")
    best = move.get("best_move_san")
    fen_before = move.get("fen_before")
    if fen_before and best and best != played:
        return _verified_exercise(
            fen_before,
            f"В этой позиции сыграно {played}. Найдите ход, который указывает движок.",
            [best],
        )
    after = move.get("after") or {}
    lines = after.get("lines") or []
    reply = (lines[0].get("pv_san") or [None])[0] if lines else None
    fen_after = move.get("fen_after")
    if fen_after and reply:
        return _verified_exercise(
            fen_after,
            "Найдите первый ход варианта движка в позиции после сыгранного хода.",
            [reply],
        )
    return None


def _verified_exercise(fen, question, expected) -> Exercise | None:
    try:
        variation(fen, expected)
    except ValueError:
        return None
    return Exercise(fen=fen, question=question, expected=expected)


def _catalog_exercise(card: dict, on_this_board: bool) -> Exercise | None:
    question = card["question_here"] if on_this_board else card["question_drill"]
    return _verified_exercise(card["fen"], question, list(card["expected"]))


class RagTrainer:
    def __init__(
        self, search: WikibooksSearch, knowledge_dir: Path, classifier=None
    ) -> None:
        self.search = search
        self.classifier = classifier
        self.games = {
            item["topic"]: item for item in _load_json(knowledge_dir / "games.json", [])
        }
        self.exercises = _load_json(knowledge_dir / "exercises.json", {})
        self.practice = _load_json(knowledge_dir / "practice.json", {})

    def explain(self, evidence: dict, question: str) -> Lesson:
        if self.classifier is not None and question.strip():
            try:
                allowed, _ = self.classifier.classify_topic(question)
            except httpx.HTTPError as error:
                raise RuntimeError("Не удалось проверить тему вопроса.") from error
            if not allowed:
                return Lesson(explanation=CHESS_ONLY_REPLY)
        asked = topic_from_question(question or "")
        opening = opening_topic(line_with_played_move(evidence))
        query = build_query(evidence, question)
        hits = self.search.search_hits(query, limit=8) if query else []
        topic = asked or opening or (hits[0].topic if hits else None)
        hit = _prefer_hit(hits, topic)
        if hit is not None:
            topic = hit.topic
        move = evidence.get("move") or {}
        game = self.games.get(topic or "")
        exercise = self._exercise(topic, move)
        sources: list[str] = []
        if hit is not None:
            sources.append(hit.url)
        practice = self.practice.get(topic or "", "https://lichess.org/practice")
        if practice not in sources:
            sources.append(practice)
        recommendation = RECOMMENDATIONS.get(topic or "")
        return Lesson(
            explanation=self._explanation(move, hit, game),
            recommendations=[recommendation] if recommendation else [],
            sources=sources,
            exercise=exercise,
        )

    def _exercise(self, topic: str | None, move: dict) -> Exercise | None:
        card = self.exercises.get(topic or "")
        if card is not None:
            on_this_board = (
                move.get("fen_before") == card["fen"]
                or move.get("fen_after") == card["fen"]
            )
            # В начале Каро-Канна упражнение — сама идея d5, а не случайный ответ движка.
            if topic == "caro_kann" and (on_this_board or line_is_early(move)):
                return _catalog_exercise(card, on_this_board)
            if topic == "fork" and not move.get("best_move_san"):
                return _catalog_exercise(card, on_this_board)
        engine_task = _engine_exercise(move)
        if engine_task is not None:
            return engine_task
        if card is not None:
            return _catalog_exercise(card, False)
        return None

    def _explanation(self, move: dict, hit: Hit | None, game: dict | None) -> str:
        san = move.get("san") or "ход"
        lines = [f"{_color_name(move.get('color'))} сыграли {san}."]
        if move.get("classification"):
            lines.append(f"Класс хода по движку: {move['classification']}.")
        if move.get("cpl") is not None:
            lines.append(f"Потеря оценки: {move['cpl']} сантипешек.")
        best = move.get("best_move_san")
        if best and best != san:
            lines.append(f"Движок предпочитает {best}.")
        elif best:
            lines.append(f"Сыгранный ход совпадает с первым ходом движка ({best}).")
        if hit is None:
            lines.append(
                "В учебной базе нет фрагмента на эту тему. Ссылку не придумываю."
            )
            return " ".join(lines)
        excerpt = hit.text.strip().split("\n")[0][:360]
        lines.append(f"Материал «{hit.heading}»: {excerpt}")
        lines.append(f"Источник: {hit.url}")
        if game is not None:
            lines.append(
                "Та же схема уже есть в базе партий: "
                f"{game['white']} — {game['black']}, {game['event']}: {game['moves']} ({game['eco']}). "
                f"Файл: {game['file']}."
            )
        return " ".join(lines)


def line_is_early(move: dict) -> bool:
    ply = move.get("ply")
    return isinstance(ply, int) and ply <= 4
