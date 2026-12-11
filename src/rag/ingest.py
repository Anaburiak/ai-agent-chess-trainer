"""Скачивает страницу Wikibooks и режет её на разделы.

Один заголовок h2 или h3 — один будущий фрагмент. Диаграммы и таблицы
пропускаются: с доски в текст попадают только буквы файлов, и поиск
начинает находить «a b c» вместо объяснения.
"""

from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

EXCLUDED_SECTIONS = {
    "contents",
    "theory table",
    "statistics",
    "see also",
    "external links",
    "references",
}

# Более частное правило стоит выше: «double check» не должен стать просто discovery.
TOPIC_RULES = (
    ("double check", "double_check"),
    ("zwischen", "zwischenzug"),
    ("discover", "discovery"),
    ("skewer", "skewer"),
    ("pin", "pin"),
    ("fork", "fork"),
    ("double attack", "fork"),
    ("sacrific", "sacrifice"),
    ("defender", "removing_defender"),
    ("batter", "battery"),
    ("exchange", "exchange"),
    ("guard", "guarding"),
    ("caro", "caro_kann"),
)

PAGES = (
    {
        "url": "https://en.wikibooks.org/wiki/Chess/Tactics",
        "filename": "wikibooks_tactics.json",
        "page_topic": "tactics",
    },
    {
        "url": "https://en.wikibooks.org/wiki/Chess_Opening_Theory/1._e4/1...c6",
        "filename": "wikibooks_caro_kann.json",
        "page_topic": "caro_kann",
    },
)

SKIP_TAGS = {"table", "style", "script", "sup"}
SKIP_CLASS_MARKS = (
    "navbox",
    "infobox",
    "toc",
    "mw-editsection",
    "reference",
    "hatnote",
    "mw-references",
)


def topic_for(heading: str, parent_topic: str | None, page_topic: str) -> str:
    folded = heading.lower()
    for needle, topic in TOPIC_RULES:
        if needle in folded:
            return topic
    return parent_topic or page_topic


class _ArticleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.content_depth: int | None = None
        self.skip_depth: int | None = None
        self.capture_tag: str | None = None
        self.capture_id: str | None = None
        self.buf: list[str] = []
        self.title = ""
        self.in_title = False
        self.blocks: list[tuple[str, str | None, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.depth += 1
        attributes = dict(attrs)
        if attributes.get("id") == "firstHeading":
            self.in_title = True
        if attributes.get("id") == "mw-content-text":
            self.content_depth = self.depth
        if self.content_depth is None or self.skip_depth is not None:
            return
        classes = attributes.get("class") or ""
        if tag in SKIP_TAGS or any(mark in classes for mark in SKIP_CLASS_MARKS):
            self.skip_depth = self.depth
            return
        if tag in {"h2", "h3", "p", "li"}:
            self.capture_tag = tag
            self.capture_id = attributes.get("id")
            self.buf = []

    def handle_endtag(self, tag: str) -> None:
        if self.capture_tag == tag and self.skip_depth is None:
            text = " ".join("".join(self.buf).split())
            if text:
                self.blocks.append((tag, self.capture_id, text))
            self.capture_tag = None
            self.buf = []
        if self.skip_depth == self.depth:
            self.skip_depth = None
        if self.content_depth == self.depth:
            self.content_depth = None
        if tag == "h1":
            self.in_title = False
        self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data
        if self.capture_tag is not None and self.skip_depth is None:
            self.buf.append(data)


def _sections_from_blocks(blocks, page_topic: str) -> list[dict[str, object]]:
    sections: list[dict[str, object]] = []
    current: dict[str, object] | None = None
    parent_topic = page_topic
    excluded = False

    def flush() -> None:
        nonlocal current
        if current is None or excluded:
            current = None
            return
        paragraphs = current["text"]
        if isinstance(paragraphs, list) and paragraphs:
            sections.append(current)
        current = None

    for tag, anchor, text in blocks:
        if tag in {"h2", "h3"}:
            flush()
            topic = topic_for(text, parent_topic if tag == "h3" else None, page_topic)
            if tag == "h2":
                parent_topic = topic
            excluded = text.lower().strip() in EXCLUDED_SECTIONS
            current = {
                "heading": text,
                "anchor": anchor or "",
                "topic": topic,
                "text": [],
            }
            continue
        if current is not None and not excluded:
            current["text"].append(text)
    flush()
    return sections


def parse_html(html: str, url: str, page_topic: str) -> dict[str, object]:
    parser = _ArticleParser()
    parser.feed(html)
    title = " ".join(parser.title.split())
    if not title:
        raise ValueError(f"Не удалось найти заголовок: {url}")
    sections = _sections_from_blocks(parser.blocks, page_topic)
    if not sections:
        raise ValueError(f"На странице нет текстовых разделов: {url}")
    return {"title": title, "url": url, "page_topic": page_topic, "sections": sections}


def fetch_page(url: str, page_topic: str) -> dict[str, object]:
    request = Request(
        url, headers={"User-Agent": "ChessAITrainer/0.1 (educational project)"}
    )
    with urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8", errors="replace")
    return parse_html(html, url, page_topic)


def write_page(document: dict[str, object], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def refresh(knowledge_dir: Path) -> list[Path]:
    written = []
    for page in PAGES:
        document = fetch_page(page["url"], page["page_topic"])
        path = knowledge_dir / page["filename"]
        write_page(document, path)
        written.append(path)
    return written


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    for path in refresh(root / "data" / "knowledge"):
        print(path)
