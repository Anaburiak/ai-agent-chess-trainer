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
                assert (
                    page.locator(".boardFrame").bounding_box()["height"]
                    == page.locator("#board").bounding_box()["height"]
                )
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

                def drag(from_square, to_square, button="left"):
                    origin = page.locator(f'[data-square="{from_square}"]')
                    target = page.locator(f'[data-square="{to_square}"]')
                    origin.scroll_into_view_if_needed()
                    start, end = origin.bounding_box(), target.bounding_box()
                    page.mouse.move(
                        start["x"] + start["width"] / 2,
                        start["y"] + start["height"] / 2,
                    )
                    page.mouse.down(button=button)
                    page.mouse.move(
                        end["x"] + end["width"] / 2,
                        end["y"] + end["height"] / 2,
                        steps=8,
                    )
                    page.mouse.up(button=button)

                page.locator("[data-workspace-study]").click()
                page.locator("#studyWorkspace #studyDeskTitle").wait_for()
                assert page.locator("#gameWorkspace").is_hidden()
                page.locator("#studyDesk #studyCorpusStat").filter(
                    has_text="документов"
                ).wait_for()
                page.keyboard.press("ArrowRight")
                page.locator("#studyDesk .study-back").click()
                page.locator("#gameWorkspace").wait_for()
                assert page.locator("#counter").inner_text() == "1 / 82"
                assert page.locator("#studyWorkspace").is_hidden()
                assert page.evaluate("window.scrollY") == 0
                assert page.locator("body > header").bounding_box()["y"] == 0

                knight = page.locator('#board [data-square="f3"]')
                knight.scroll_into_view_if_needed()
                original_piece = knight.locator(".piece")
                bounds = original_piece.bounding_box()
                x = round(bounds["x"] + bounds["width"] * 0.3)
                y = round(bounds["y"] + bounds["height"] * 0.3)
                page.mouse.move(x, y)
                page.mouse.down()
                dragged_piece = page.locator("body > .draggedPiece")
                assert dragged_piece.is_visible()
                preview = dragged_piece.bounding_box()
                assert preview["x"] + preview["width"] / 2 == pytest.approx(x, abs=1)
                assert preview["y"] + preview["height"] / 2 == pytest.approx(y, abs=1)
                page.mouse.up()
                assert dragged_piece.count() == 0
                assert knight.locator(".pickedUp").count() == 0
                assert original_piece.is_visible()
                assert page.locator("#counter").inner_text() == "1 / 82"

                circle = page.locator('#drawnMarks circle[data-circle="f3"]')
                source = page.locator("#source")
                original_source_y = source.bounding_box()["y"]
                assert page.locator(".boardActions").is_hidden()
                knight.click(button="right")
                assert circle.count() == 1
                assert circle.get_attribute("cx") == "5.5"
                assert circle.get_attribute("cy") == "5.5"
                assert page.locator("#back").is_visible()
                assert source.bounding_box()["y"] > original_source_y
                knight.click(button="right")
                assert circle.count() == 0
                assert source.bounding_box()["y"] == pytest.approx(
                    original_source_y, abs=1
                )

                empty_square = page.locator('#board [data-square="h4"]')
                empty_circle = page.locator('#drawnMarks circle[data-circle="h4"]')
                empty_square.click(button="right")
                assert empty_circle.count() == 1
                assert empty_circle.get_attribute("cx") == "7.5"
                assert empty_circle.get_attribute("cy") == "4.5"
                empty_square.click(button="right")
                assert empty_circle.count() == 0

                knight.click(button="right")
                empty_square.click(button="right")
                drag("f3", "g5", "right")
                arrow = page.locator(
                    '#drawnMarks polygon[data-from="f3"][data-to="g5"]'
                )
                assert arrow.count() == 1
                assert arrow.get_attribute("transform").startswith("translate(5.5 ")
                assert len(arrow.get_attribute("points").split()) == 7
                page.locator("#flip").click()
                assert (
                    page.locator(".square").first.get_attribute("data-square") == "h1"
                )
                assert arrow.get_attribute("transform").startswith("translate(2.5 ")
                assert circle.get_attribute("cx") == "2.5"
                assert circle.get_attribute("cy") == "2.5"
                assert empty_circle.get_attribute("cx") == "0.5"
                assert empty_circle.get_attribute("cy") == "3.5"
                drag("f3", "g5", "right")
                assert arrow.count() == 0
                assert circle.count() == 1
                drag("f3", "g5", "right")
                empty_square.click()
                assert arrow.count() == 0
                assert circle.count() == 0
                assert empty_circle.count() == 0
                knight.click(button="right")
                drag("f3", "g5", "right")
                drag("f3", "g5")
                assert page.locator("#counter").inner_text() == "Расстановка"
                assert (
                    page.locator('[data-square="g5"] .piece use').get_attribute("href")
                    == "/pieces.svg#wn"
                )
                assert arrow.count() == 0
                assert circle.count() == 0
                drag("g5", "g6")
                assert (
                    page.locator('[data-square="g6"] .piece use').get_attribute("href")
                    == "/pieces.svg#wn"
                )
                page.locator("#back").click()
                assert page.locator("#counter").inner_text() == "1 / 82"
                drag("e7", "e4")
                page.wait_for_selector('[data-square="e4"] .piece')
                assert page.locator("#counter").inner_text() == "Расстановка"
                page.locator("#back").click()
                drag("f3", "g5", "right")
                drag("e7", "e5")
                page.wait_for_selector('[data-square="e5"] .piece')
                assert page.locator("#counter").inner_text() == "Вариант 1/1"
                assert arrow.count() == 0
                assert page.get_by_role("button", name="Расставить фигуры").count() == 0
                drag("f3", "g5", "right")
                assert arrow.count() == 1
                drag("f3", "f6")
                assert (
                    page.locator('[data-square="f6"] .piece use').get_attribute("href")
                    == "/pieces.svg#wn"
                )
                assert page.locator("#counter").inner_text() == "Расстановка"
                assert arrow.count() == 0
                page.locator("#back").click()
                assert page.locator("#counter").inner_text() == "1 / 82"
                assert (
                    page.locator('[data-square="e7"] .piece use').get_attribute("href")
                    == "/pieces.svg#bp"
                )
                assert (
                    page.locator('[data-square="f3"] .piece use').get_attribute("href")
                    == "/pieces.svg#wn"
                )
                assert page.locator("#drawnMarks > *").count() == 0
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
                    page.set_viewport_size({"width": 320, "height": 620})
                    page.wait_for_function(
                        "document.querySelector('.review-chart').viewBox.baseVal.width < 300"
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )
                    page.set_viewport_size({"width": 1440, "height": 920})
                    page.wait_for_function(
                        "document.querySelector('.review-chart').viewBox.baseVal.width > 450"
                    )
                    stats = page.locator(".review-comparison")
                    assert "Smoke" in stats.inner_text()
                    assert stats.locator("tbody tr").count() == 13
                    played = stats.locator("tr").filter(has_text="Сыграно ходов")
                    assert played.locator("td").all_inner_texts() == ["2", "2"]
                    assert page.locator("#loadStudyReview").count() == 0
                    page.locator("#coachStudyReview").click()
                    materials = page.locator("#studyReviewResult a")
                    materials.first.wait_for()
                    assert materials.first.get_attribute("href").startswith(
                        "/api/study/page/"
                    )
                    page.locator("#studyLevel").select_option("advanced")
                    page.get_by_text(
                        "Оценка с твоей стороны", exact=False
                    ).first.wait_for()
                    assert page.locator(".study-engine-details[open]").count() > 0
                    page.locator("#studyLevel").select_option("beginner")
                    page.get_by_text(
                        "Вернись на ход назад", exact=False
                    ).first.wait_for()
                    assert page.locator(".study-engine-details[open]").count() == 0
                    page.locator("#studyReviewResult article button").first.click()
                    assert page.locator("#counter").inner_text() == "1 / 4"
                    saved_fact = {
                        "id": "browser-fixture",
                        "habit": "missed_chance",
                        "text": "Упускаю выигрышные возможности",
                        "practice": "Проверь шахи и взятия.",
                    }
                    deleted = []

                    def review_with_memory(route):
                        response = route.fetch()
                        data = response.json()
                        data["remembered"] = [] if deleted else [saved_fact]
                        route.fulfill(response=response, json=data)

                    def delete_memory(route):
                        deleted.append(route.request.method)
                        route.fulfill(json={"ok": True})

                    page.route("**/study-review?*", review_with_memory)
                    page.route(
                        "**/memory/browser-fixture?confirmed=true", delete_memory
                    )
                    page.evaluate(
                        "document.dispatchEvent(new Event('study-memory-changed'))"
                    )
                    remove = page.get_by_role("button", name="Удалить из памяти")
                    page.once("dialog", lambda dialog: dialog.dismiss())
                    remove.click()
                    assert not deleted
                    page.once("dialog", lambda dialog: dialog.accept())
                    remove.click()
                    page.get_by_text(
                        "Здесь появятся ошибки, которые ты сохранишь для следующих партий."
                    ).wait_for()
                    assert remove.count() == 0
                    assert deleted == ["DELETE"]
                    page.unroute("**/study-review?*", review_with_memory)
                    page.unroute(
                        "**/memory/browser-fixture?confirmed=true", delete_memory
                    )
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
                page.set_viewport_size({"width": 320, "height": 420})
                board = page.locator("#board").bounding_box()
                assert board["width"] == pytest.approx(board["height"], abs=1)
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.locator("#import").click()
                modal = page.locator("#dialog")
                assert modal.is_visible()
                assert modal.bounding_box()["height"] <= 420
                page.keyboard.press("Escape")

                page.locator("#openFen").click()
                fen_dialog = page.locator("#fenDialog")
                field = fen_dialog.locator("#fenInput")
                fen_dialog.locator("#fenExample").click()
                correct_fen = field.input_value()
                assert field.bounding_box()["width"] == pytest.approx(
                    fen_dialog.locator("#fenForm").bounding_box()["width"], abs=1
                )
                field.fill(correct_fen.replace("PPPPP2P", "PPPPPP1P"))
                fen_dialog.locator('button[type="submit"].primary').click()
                fen_dialog.locator("#fenStatus").filter(
                    has_text="больше восьми пешек"
                ).wait_for()
                assert field.get_attribute("aria-invalid") == "true"
                try:
                    engine_binary()
                except RuntimeError:
                    pass
                else:
                    fen_dialog.locator("#fenExample").click()
                    fen_dialog.locator('button[type="submit"].primary').click()
                    fen_dialog.locator("#fenLines").filter(has_text="Qh4#").wait_for()
                    assert fen_dialog.locator("#fenBoard > div").count() == 64
                    assert field.get_attribute("aria-invalid") is None
                page.keyboard.press("Escape")

                page.locator("[data-workspace-study]").click()
                page.locator("#studyDeskTitle").wait_for()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.goto(url + "/study.html")
                page.locator("#studyDeskTitle").wait_for()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.goto(url + "/api/study/page/ending#page-2")
                assert page.locator('meta[name="viewport"]').count() == 1
                assert page.locator("#page-2").is_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                assert not errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
