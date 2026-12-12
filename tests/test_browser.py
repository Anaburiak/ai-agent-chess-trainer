"""Optional real-browser integration. Install Playwright and its Chromium first."""

import json
import os
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

import chess.pgn
import pytest

from src.analyzer.stockfish import engine_binary


def test_browser_workflow(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = {**os.environ, "CHESS_DB": str(tmp_path / "browser.db")}
    with subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "src.api:app", "--port", str(port)], env=env
    ) as server:
        try:
            for _ in range(120):
                try:
                    with urlopen(url + "/api/games", timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            with playwright.sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CHESS_BROWSER"))
                page = browser.new_page(viewport={"width": 1440, "height": 920})
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.goto(url)
                page.wait_for_selector("#board .square:nth-child(64)")
                assert "Byrne" in page.locator("h1").inner_text()
                assert (
                    page.locator("#history").bounding_box()["x"]
                    > page.locator("#board").bounding_box()["x"]
                )
                page.keyboard.press("ArrowRight")
                assert page.locator("#counter").inner_text() == "1 / 82"
                assert (
                    page.locator('[data-square="f3"] .piece use').get_attribute("href")
                    == "/pieces.svg#wn"
                )
                page.locator("#flip").click()
                assert (
                    page.locator(".square").first.get_attribute("data-square") == "h1"
                )
                page.locator("#import").click()
                page.locator("#pgn").fill("bad game")
                page.locator("#submit").click()
                page.wait_for_function(
                    "document.querySelector('#importError').textContent.length > 0"
                )
                page.locator("#file").set_input_files(
                    {
                        "name": "mini.pgn",
                        "mimeType": "text/plain",
                        "buffer": b'[White "Smoke"]\n\n1. f3 e5 2. g4 Qh4# 0-1',
                    }
                )
                page.locator("#submit").click()
                page.wait_for_selector('h1:text("Smoke")')
                try:
                    engine_binary()
                except RuntimeError:
                    pass
                else:
                    page.locator("#analyze").click()
                    page.wait_for_selector(
                        '#status:text("Анализ сохранён")', timeout=30000
                    )
                    page.locator("[data-ply='1'] .quality").wait_for()
                    chart = page.locator(".review-chart")
                    chart.wait_for()
                    stats = page.locator(".review-comparison")
                    assert "Smoke" in stats.inner_text()
                    assert stats.locator("tbody tr").count() == 13
                    played = stats.locator("tr").filter(has_text="Сыграно ходов")
                    assert played.locator("td").all_inner_texts() == ["2", "2"]
                    chart.click(
                        position={"x": chart.bounding_box()["width"] * 0.52, "y": 45}
                    )
                    assert page.locator("#counter").inner_text() == "2 / 4"
                    page.locator(".review-moment").first.click()
                    expected = page.locator(".review-moment").first.get_attribute(
                        "data-review-ply"
                    )
                    assert page.locator("#counter").inner_text() == f"{expected} / 4"
                    page.locator("[data-ply='1']").click()
                    assert page.locator("#board .quality").count() == 1
                    page.locator("#first").click()
                    page.locator("#variants button").first.click()
                    page.wait_for_selector("#back:visible")
                    page.locator("#back").click()
                    with page.expect_download() as downloading:
                        page.locator("#export").click()
                    assert downloading.value.suggested_filename.endswith(".json")
                    with page.expect_download() as downloading_pgn:
                        page.locator("#exportPgn").click()
                    assert downloading_pgn.value.suggested_filename.endswith(".pgn")
                    with downloading_pgn.value.path().open(encoding="utf-8") as file:
                        exported = chess.pgn.read_game(file)
                    assert not exported.errors
                    annotated = {
                        str(ply)
                        for ply, node in enumerate(exported.mainline(), 1)
                        if node.comment
                    }
                    review_moves = set(
                        page.locator(".review-moment").evaluate_all(
                            "(buttons) => buttons.map(button => button.dataset.reviewPly)"
                        )
                    )
                    assert annotated and annotated == review_moves
                    page.locator("#last").click()
                    assert "мат" in page.locator("#score").inner_text()
                    assert "мат" in page.locator("#reviewChartValue").inner_text()
                    page.route(
                        "**/api/trainer",
                        lambda route: route.fulfill(json={"connected": True}),
                    )

                    session_headers = []

                    def mock_chat(route):
                        session_headers.append(route.request.headers["x-chat-session"])
                        body = route.request.post_data_json
                        assert (
                            body["ply"] == 1
                            and body["question"] == "Как оценить ход?\nПоясни."
                        )
                        turn = {
                            "answer": "**Проверенный ответ** [Посторонняя ссылка](https://example.com)",
                            "question": body["question"],
                            "ply": 1,
                            "fen": body["fen"],
                            "discussed_move": {
                                "ply": 4,
                                "move_number": 2,
                                "color": "black",
                                "san": "Qh4#",
                            },
                            "sources": [
                                {
                                    "title": "Вилки и двойные удары",
                                    "url": "https://en.wikibooks.org/wiki/Chess/Tactics#Forks_and_Double_Attacks",
                                },
                            ],
                        }
                        route.fulfill(
                            content_type="application/x-ndjson",
                            body=json.dumps(
                                {"type": "delta", "text": "**Проверенный ответ**"}
                            )
                            + "\n"
                            + json.dumps({"type": "complete", "turn": turn})
                            + "\n",
                        )

                    page.route(
                        "**/api/games/*/chat",
                        lambda route: (
                            mock_chat(route)
                            if route.request.method == "POST"
                            else route.continue_()
                        ),
                    )
                    page.reload()
                    page.wait_for_selector('#status:text("Анализ сохранён")')
                    page.locator("[data-ply='1']").click()
                    page.locator("#question").fill("Как оценить ход?")
                    page.locator("#question").press("Shift+Enter")
                    page.locator("#question").press("End")
                    page.keyboard.insert_text("Поясни.")
                    page.locator("#question").press("Enter")
                    page.wait_for_selector('#chatLog strong:text("Проверенный ответ")')
                    assert page.locator("#chatLog a").count() == 1
                    assert page.locator("#chatLog a").get_attribute("href") == (
                        "https://en.wikibooks.org/wiki/Chess/Tactics#Forks_and_Double_Attacks"
                    )
                    assert (
                        "Разбираем · 2… Qh4#"
                        in page.locator(".chatUser small").inner_text()
                    )
                    with page.expect_request(
                        lambda request: (
                            request.url.endswith("/chat") and request.method == "GET"
                        )
                    ) as reloaded:
                        page.reload()
                    assert (
                        reloaded.value.headers["x-chat-session"] != session_headers[0]
                    )
                    page.wait_for_selector('#status:text("Анализ сохранён")')
                    assert page.locator(".chatUser").count() == 0
                    assert "Smoke" in page.locator("h1").inner_text()
                    assert page.locator(".review-comparison").is_visible()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Удалить Smoke").click()
                page.wait_for_selector('h1:text("Byrne")')
                page.route(
                    "**/api/trainer",
                    lambda route: route.fulfill(json={"connected": True}),
                )
                page.reload()
                page.wait_for_selector("#coachMode:text('Yandex AI Studio')")
                assert page.get_by_role("button", name="Спросить").is_enabled()
                assert not errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
