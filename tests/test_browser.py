"""Optional real-browser integration. Install Playwright and its Chromium first."""

import os
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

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
                assert page.locator('[data-square="f3"]').inner_text().strip() == "♞"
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
                    solution = (
                        page.locator("#variants button")
                        .first.inner_text()
                        .split(" · ")[-1]
                    )
                    page.locator('[data-prompt="exercise"]').click()
                    assert (
                        page.locator("#coachState").inner_text()
                        == "Предлагает упражнение"
                    )
                    assert not page.locator("#arrow").is_visible()
                    page.locator("#question").fill(solution)
                    page.locator("#question").press("Enter")
                    assert "Точно." in page.locator("#lesson").inner_text()
                    page.locator('[data-prompt="line"]').click()
                    assert solution in page.locator("#lesson").inner_text()
                    page.locator("#variants button").first.click()
                    page.wait_for_selector("#back:visible")
                    page.locator("#back").click()
                    with page.expect_download() as downloading:
                        page.locator("#export").click()
                    assert downloading.value.suggested_filename.endswith(".json")
                    page.locator("#last").click()
                    assert "мат" in page.locator("#score").inner_text()
                    page.route(
                        "**/api/trainer",
                        lambda route: route.fulfill(json={"connected": True}),
                    )
                    pending = []
                    page.route(
                        "**/trainer/*?mode=*", lambda route: pending.append(route)
                    )
                    page.reload()
                    page.wait_for_selector('#status:text("Анализ сохранён")')
                    page.locator("[data-ply='1']").click()
                    page.locator("#question").fill("Как оценить ход?")
                    page.locator("#ask").click()
                    page.wait_for_selector('#coachState:text("Думает")')
                    page.wait_for_timeout(100)
                    pending.pop().fulfill(
                        json={
                            "connected": True,
                            "lesson": {
                                "explanation": "Проверенный ответ агента",
                                "sources": [],
                                "recommendations": [],
                            },
                        }
                    )
                    page.wait_for_selector('#lesson:text("Проверенный ответ агента")')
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
                page.wait_for_selector("#coachMode:text('Учебный агент')")
                assert page.get_by_role("button", name="Спросить").is_enabled()
                assert not errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
