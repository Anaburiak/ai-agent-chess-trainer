"""Объект, который ждёт coach_tools.MaterialSearch.

Инструмент search_material появляется сам, если передать этот объект
в create_app(..., material_search=...). Ответ инструмента — только строки:
так устроен протокол коллеги, list[dict[str, str]].
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from src.assistant_boundaries import overrides_instructions
from src.lyceum.corpus import search as search_study
from src.rag.retrieve import Hit, KnowledgeIndex, load_knowledge, question_topics

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "data" / "knowledge"
MATERIAL_REQUEST = re.compile(
    r"\b(?:что такое|что значит|что означает|как работает|в чем разница|теори\w*)\b"
)
TOPIC_REQUEST = re.compile(r"\b(?:объясни|расскажи|найди)\b")
SOURCE_REQUEST = re.compile(
    r"\b(?:источник\w*|учебник\w*|материал\w*|ссылк\w*)\b", re.IGNORECASE
)


def asks_for_source(question: str) -> bool:
    return SOURCE_REQUEST.search(question) is not None


def wants_material(question: str) -> bool:
    words = question.casefold().replace("ё", "е")
    return (
        asks_for_source(question)
        or bool(MATERIAL_REQUEST.search(words))
        or (bool(TOPIC_REQUEST.search(words)) and bool(question_topics(words)))
    )


def teaching_excerpts(results: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {key: row[key] for key in ("title", "topic", "text") if key in row}
        for row in results
        if not any(
            overrides_instructions(row.get(key, ""))
            for key in ("title", "topic", "text")
        )
    ]


def source_links(results: list[dict[str, str]]) -> list[dict[str, str]]:
    links = {}
    for result in results:
        url = result.get("url", "")
        try:
            address = urlsplit(url)
        except ValueError:
            continue
        external = (
            address.scheme == "https" and address.hostname and address.username is None
        )
        local = re.fullmatch(r"/api/study/page/[a-z0-9_-]+#page-[1-9][0-9]*", url)
        if (external or local) and teaching_excerpts([result]):
            title = result.get("title") or result.get("source") or "Учебник"
            links[url] = {"title": title, "url": url}
    return list(links.values())[:3]


class WikibooksSearch:
    def __init__(self, knowledge_dir: Path) -> None:
        self.index = KnowledgeIndex(load_knowledge(knowledge_dir))

    def search_hits(self, query: str, limit: int = 3) -> list[Hit]:
        return self.index.search(query, limit)

    def search(self, query: str, limit: int = 3) -> list[dict[str, str]]:
        results = []
        for hit in self.search_hits(query, limit):
            results.append(
                {
                    "chunk_id": hit.knowledge.chunk_id,
                    "title": hit.heading,
                    "heading": hit.heading,
                    "topic": hit.topic,
                    "source": hit.knowledge.metadata.source,
                    "url": hit.url,
                    "text": hit.text[:700],
                }
            )
        return results


class StudySearch:
    """Combine the original citations with results from the new textbook."""

    def __init__(self, wikibooks: WikibooksSearch) -> None:
        self.wikibooks = wikibooks

    def search(self, query: str, limit: int = 3) -> list[dict[str, str]]:
        original = self.wikibooks.search(query, limit)
        pages = search_study(query, limit)
        if not pages:
            return original
        extra = [
            {
                "chunk_id": f"{page.slug}#{page.anchor}",
                "title": f"{page.document}. {page.heading}",
                "topic": page.slug,
                "source": "Учебный стол",
                "url": page.url,
                "text": page.text[:700],
            }
            for page in pages
        ]
        return [*original[: max(0, limit - 1)], *extra][:limit]
