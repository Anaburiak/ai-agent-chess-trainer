"""Объект, который ждёт coach_tools.MaterialSearch.

Инструмент search_material появляется сам, если передать этот объект
в create_app(..., material_search=...). Ответ инструмента — только строки:
так устроен протокол коллеги, list[dict[str, str]].
"""

from __future__ import annotations

from pathlib import Path

from src.rag.retrieve import Hit, KnowledgeIndex, load_knowledge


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
