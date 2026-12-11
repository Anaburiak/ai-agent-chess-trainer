"""Поиск по уже нарезанным разделам.

Вектор здесь — это сколько раз каждое слово встретилось во фрагменте.
Для двух десятков абзацев этого хватает, и жюри может прогнать урок без ключа API.
Тот же протокол embed() потом можно отдать модели эмбеддингов: search() менять не придётся.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from src.rag.models import Knowledge

_WORD_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)
QUERY_STOP_WORDS = frozenset(
    [
        "а",
        "в",
        "во",
        "где",
        "для",
        "есть",
        "и",
        "из",
        "или",
        "как",
        "ли",
        "мне",
        "на",
        "найди",
        "об",
        "объясни",
        "по",
        "подскажи",
        "про",
        "расскажи",
        "себя",
        "ссылку",
        "ссылкой",
        "такой",
        "такое",
        "теорию",
        "что",
        "это",
        "источник",
        "материал",
        "покажи",
        "дай",
        "приведи",
        "защита",
        "ход",
        "хода",
        "шахматы",
        "шахматах",
        "the",
        "is",
        "in",
        "a",
        "of",
        "what",
        "explain",
    ]
)

# Синонимы живут в индексе, а не в цитате. Игрок спрашивает «вилка»,
# а учебник написан словом fork.
TOPIC_HINTS = {
    "fork": "вилка двойной удар fork double attack knight royal",
    "pin": "связка pin pinned absolute relative",
    "skewer": "рентген skewer",
    "discovery": "вскрытое нападение вскрытый шах discovered discovery",
    "double_check": "двойной шах double check",
    "sacrifice": "жертва sacrifice",
    "zwischenzug": "промежуточный ход zwischenzug intermezzo",
    "removing_defender": "защита защитник overloaded defender",
    "battery": "батарея батареи ладьи battery",
    "exchange": "размен exchange",
    "guarding": "защита guarding defended",
    "caro_kann": "каро канн caro kann c6 d5 центр дебют opening",
    "tactics": "тактика tactic",
}

_QUESTION_RULES = (
    (r"двойн\w*\s+шах|double check", "double_check"),
    (r"вилк|\bfork\w*|двойн\w*\s+удар", "fork"),
    (r"связк|\bpin\w*\b", "pin"),
    (r"рентген|сквозн\w*\s+удар|skewer", "skewer"),
    (r"вскрыт|discover", "discovery"),
    (r"жертв|sacrific", "sacrifice"),
    (r"промежуточ|zwischen|intermezzo", "zwischenzug"),
    (r"каро|\bcaro\b", "caro_kann"),
    (r"устранен\w*\s+защитник|remov\w* the defender", "removing_defender"),
    (r"батаре|batter", "battery"),
    (r"размен|\bexchange\b", "exchange"),
    (r"защит\w*\s+фигур|\bguarding\b", "guarding"),
    (r"\bтактик\w*|\btactics\b", "tactics"),
)


@dataclass(frozen=True)
class Hit:
    knowledge: Knowledge
    score: float

    @property
    def topic(self) -> str:
        return self.knowledge.metadata.topic

    @property
    def heading(self) -> str:
        return self.knowledge.metadata.section

    @property
    def url(self) -> str:
        return self.knowledge.metadata.url

    @property
    def text(self) -> str:
        return self.knowledge.text


def tokenize(text: str) -> list[str]:
    return [word.lower() for word in _WORD_RE.findall(text)]


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("Нужны векторы одной ненулевой размерности")
    if not all(math.isfinite(value) for value in (*left, *right)):
        raise ValueError("В векторе есть нечисло")
    dot = sum(x * y for x, y in zip(left, right))
    norm_left = math.sqrt(sum(x * x for x in left))
    norm_right = math.sqrt(sum(y * y for y in right))
    if norm_left == 0.0 or norm_right == 0.0:
        return 0.0
    return dot / (norm_left * norm_right)


class WordOverlapEmbedder:
    """Считает частоты слов из словаря базы."""

    def __init__(self, vocabulary: list[str]) -> None:
        self._index = {word: position for position, word in enumerate(vocabulary)}

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        width = len(self._index)
        for text in texts:
            vector = [0.0] * width
            for word in tokenize(text):
                position = self._index.get(word)
                if position is not None:
                    vector[position] += 1.0
            vectors.append(vector)
        return vectors


def section_url(page_url: str, anchor: str) -> str:
    if not anchor:
        return page_url
    return f"{page_url}#{quote(anchor, safe='')}"


def load_knowledge(knowledge_dir: Path) -> list[Knowledge]:
    chunks: list[Knowledge] = []
    for path in sorted(Path(knowledge_dir).glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        # games.json и exercises.json лежат рядом, но это не учебник.
        if not isinstance(document, dict) or "sections" not in document:
            continue
        page_url = document["url"]
        title = document.get("title") or path.stem
        for number, section in enumerate(document["sections"]):
            paragraphs = section["text"]
            text = paragraphs if isinstance(paragraphs, str) else "\n".join(paragraphs)
            text = text.strip()
            if not text:
                continue
            chunks.append(
                Knowledge(
                    chunk_id=f"{path.stem}#{number}",
                    text=text,
                    metadata={
                        "source": "Wikibooks",
                        "url": section_url(page_url, section.get("anchor") or ""),
                        "section": section["heading"],
                        "topic": section.get("topic")
                        or document.get("page_topic")
                        or title,
                        "language": document.get("language", "en"),
                    },
                )
            )
    return chunks


def index_text(chunk: Knowledge) -> str:
    hint = TOPIC_HINTS.get(chunk.metadata.topic, "")
    return f"{hint}\n{chunk.metadata.section}\n{chunk.text}"


class KnowledgeIndex:
    def __init__(self, chunks: list[Knowledge]) -> None:
        self.chunks = chunks
        vocabulary = sorted(
            {word for chunk in chunks for word in tokenize(index_text(chunk))}
        )
        self.embedder = WordOverlapEmbedder(vocabulary)
        self._vectors = self.embedder.embed([index_text(chunk) for chunk in chunks])

    def search(self, query: str, limit: int = 3) -> list[Hit]:
        if not isinstance(limit, int) or limit <= 0:
            raise ValueError("limit должен быть положительным целым")
        if not self.chunks:
            return []
        terms = set(tokenize(query)) - QUERY_STOP_WORDS
        topics = question_topics(query)
        query_vector = self.embedder.embed([" ".join(sorted(terms))])[0]
        scored = []
        for chunk, vector in zip(self.chunks, self._vectors):
            topic = chunk.metadata.topic
            topic_match = topic in topics or (
                "tactics" in topics and topic != "caro_kann"
            )
            heading_match = terms.intersection(tokenize(chunk.metadata.section))
            if not (topic_match if topics else heading_match):
                continue
            relevance = cosine_similarity(query_vector, vector)
            # A section title identifies a definition more reliably than a passing mention.
            score = relevance + len(heading_match)
            if topic_match:
                score += 1
            scored.append(Hit(chunk, score))
        scored.sort(key=lambda hit: hit.score, reverse=True)
        return scored[:limit]


def question_topics(question: str) -> list[str]:
    return [
        topic
        for pattern, topic in _QUESTION_RULES
        if re.search(pattern, question, re.IGNORECASE)
    ]


def topic_from_question(question: str) -> str | None:
    return next(iter(question_topics(question)), None)


def opening_topic(uci_moves: list[str]) -> str | None:
    if len(uci_moves) >= 2 and uci_moves[0] == "e2e4" and uci_moves[1] == "c7c6":
        return "caro_kann"
    return None


def line_with_played_move(evidence: dict) -> list[str]:
    history = list(evidence.get("history") or [])
    uci = (evidence.get("move") or {}).get("uci")
    if uci:
        history.append(uci)
    return history


def build_query(evidence: dict, question: str) -> str:
    move = evidence.get("move") or {}
    parts = [
        question or "",
        str(move.get("san") or ""),
        str(move.get("classification") or ""),
    ]
    asked = topic_from_question(question or "")
    opening = opening_topic(line_with_played_move(evidence))
    if asked:
        parts.append(TOPIC_HINTS.get(asked, ""))
    if opening and not asked:
        parts.append(TOPIC_HINTS.get(opening, ""))
    return " ".join(part for part in parts if part).strip()
