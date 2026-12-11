import json
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parents[2]
REPORTS_DIR = BASE_DIR / "data" / "db_knowledge"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

EXCLUDED_SECTIONS = {
    "theory table",
    "see also",
    "external links",
    "references",
}

URL = "https://en.wikibooks.org/wiki/Chess_Opening_Theory/1._e4/1...c6"
# URL = "https://en.wikibooks.org/wiki/Chess_Opening_Theory/1._e4"


def extract_page(
    url: str, reports_dir=REPORTS_DIR, excluded_sections=EXCLUDED_SECTIONS
) -> dict:
    headers = {"User-Agent": "ChessAITrainer/0.1 (educational project)"}

    response = requests.get(url, headers=headers, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    title_tag = soup.select_one("#firstHeading")
    content = soup.select_one("#mw-content-text .mw-parser-output")

    if title_tag is None or content is None:
        raise ValueError("Не удалось найти заголовок или содержимое статьи")

    # Удаляем элементы интерфейса, которые не относятся к статье
    for element in content.select(
        ".mw-editsection, .reference, .mw-references-wrap, .toc, .navbox, .metadata"
    ):
        element.decompose()

    sections = []

    # Отслеживаем текущий H2 (родительский раздел)
    current_h2 = ""

    # Инициализируем самую первую секцию (до первого заголовка)
    current_section = {
        "heading": title_tag.get_text(" ", strip=True),
        "path": [title_tag.get_text(" ", strip=True)],
        "text": [],
    }
    is_excluded = False

    for element in content.find_all(["h2", "h3", "p", "ul", "ol"], recursive=True):
        if element.name == "h2":
            # Сохраняем предыдущую секцию, если она не пустая и не исключена
            if current_section["text"] and not is_excluded:
                sections.append(current_section)

            # Начинаем новый H2
            current_h2 = element.get_text(" ", strip=True)
            current_section = {"heading": current_h2, "path": [current_h2], "text": []}
            is_excluded = current_h2.lower().strip() in excluded_sections

        elif element.name == "h3":
            # Сохраняем предыдущую секцию
            if current_section["text"] and not is_excluded:
                sections.append(current_section)

            # Начинаем новый H3 (дочерний)
            h3_text = element.get_text(" ", strip=True)

            # Формируем иерархию: если есть H2, добавляем его в путь
            path = [current_h2, h3_text] if current_h2 else [h3_text]

            current_section = {"heading": h3_text, "path": path, "text": []}

            # Проверяем, не исключена ли эта H3 (или её родитель H2)
            is_excluded = (
                h3_text.lower().strip() in excluded_sections
                or current_h2.lower().strip() in excluded_sections
            )

        elif element.name in ("p", "ul", "ol"):
            if not is_excluded:
                text = element.get_text(" ", strip=True)
                if text:
                    current_section["text"].append(text)

    # Сохраняем последнюю секцию
    if current_section["text"] and not is_excluded:
        sections.append(current_section)

    parsed_webpage = {
        "title": title_tag.get_text(" ", strip=True),
        "url": url,
        "sections": sections,
    }

    # name = sections[0]['heading'].replace("/", " ")
    name = "1_e4"
    out = reports_dir / f"wikibook_{name}.json"
    out.write_text(
        json.dumps(parsed_webpage, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return parsed_webpage


if __name__ == "__main__":
    document = extract_page(URL)

    for section in document["sections"]:
        print(f"\n## {section['heading']}")
        print("\n".join(section["text"]))


# Вместо soup.p найди контейнер основной статьи. У MediaWiki это обычно:
# - #firstHeading — заголовок страницы;
# - #mw-content-text .mw-parser-output — содержимое статьи;
# - h2, h3 — заголовки разделов и подразделов;
# - p, ul, ol — текст и списки.

"""Цель: получить чистый структурированный документ из страницы Caro-Kann.
1. Вынеси загрузку страницы в отдельную функцию extract_page(url) в loader.py.
2. Извлекай заголовок, разделы и текстовые абзацы. Не загружай меню, навигацию и ссылки редактирования.
3. Сохраняй исходный URL и название раздела для каждого фрагмента.
4. Обрабатывай ошибки HTTP-запроса и отсутствие основного контейнера статьи.
5. Сохрани результат в JSON, чтобы можно было проверить его без повторной загрузки сайта.
6. Проверь, что текст не дублируется и что SAN-записи вроде 2. d4 и 2...d5 не теряются.
Критерий готовности: открываешь JSON и видишь читаемый материал, разделённый по смысловым заголовкам, с корректными URL."""

"""Для сохранения результата можешь использовать стандартный модуль json.
Не нужно пока писать сложный универсальный парсер для всех сайтов: мы работаем с одним источником и можем учитывать его особенности."""
