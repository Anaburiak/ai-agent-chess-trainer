"""Поиск по учебнику. Ссылка ведёт на страницу раздела, а не на выдуманный адрес."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from src.assistant_boundaries import overrides_instructions
from src.lyceum.store import CORPUS_DIR

_WORD = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)
_STOP = frozenset(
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
        "что",
        "это",
        "какой",
        "какая",
        "какие",
        "когда",
        "почему",
        "зачем",
        "себя",
        "меня",
        "мой",
        "моя",
        "учебник",
        "страница",
        "раздел",
        "ссылка",
        "the",
        "a",
        "of",
        "is",
        "in",
        "to",
    ]
)


@dataclass(frozen=True)
class Page:
    document: str
    title: str
    slug: str
    heading: str
    anchor: str
    number: int
    text: str

    @property
    def url(self) -> str:
        return f"/api/study/page/{self.slug}#{self.anchor}"


def load_pages(corpus_dir: Path | None = None) -> list[Page]:
    folder = Path(corpus_dir) if corpus_dir is not None else CORPUS_DIR
    pages: list[Page] = []
    for path in sorted(folder.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        slug = document["slug"]
        title = document["title"]
        for section in document["sections"]:
            text = section["text"].strip()
            if not text:
                continue
            pages.append(
                Page(
                    document=title,
                    title=title,
                    slug=slug,
                    heading=section["heading"],
                    anchor=section["anchor"],
                    number=int(section["page"]),
                    text=text,
                )
            )
    return pages


def documents(corpus_dir: Path | None = None) -> list[dict]:
    folder = Path(corpus_dir) if corpus_dir is not None else CORPUS_DIR
    rows = []
    for path in sorted(folder.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        rows.append(
            {
                "slug": document["slug"],
                "title": document["title"],
                "pages": len(document["sections"]),
            }
        )
    return rows


def is_teaching_page(page: Page) -> bool:
    return not any(
        overrides_instructions(value)
        for value in (page.document, page.heading, page.text)
    )


def _tokens(text: str) -> set[str]:
    return {
        word.casefold().replace("ё", "е")
        for word in _WORD.findall(text)
        if word.casefold().replace("ё", "е") not in _STOP and len(word) > 2
    }


def search(query: str, limit: int = 3, corpus_dir: Path | None = None) -> list[Page]:
    if limit <= 0:
        raise ValueError("limit должен быть положительным.")
    words = _tokens(query)
    if not words:
        return []
    scored: list[tuple[int, Page]] = []
    for page in load_pages(corpus_dir):
        if not is_teaching_page(page):
            continue
        heading = _tokens(page.heading)
        body = _tokens(page.text)
        score = len(words & body) + 2 * len(words & heading)
        if score >= 2 or (len(words) == 1 and words & (body | heading)):
            scored.append((score, page))
    scored.sort(key=lambda item: (-item[0], item[1].slug, item[1].number))
    return [page for _, page in scored[:limit]]
