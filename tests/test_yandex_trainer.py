import json

import httpx
import pytest

from src.yandex_trainer import ENDPOINT, configured_trainer


def test_yandex_contract(monkeypatch):
    monkeypatch.setenv("YANDEX_API_KEY", "fixture")
    monkeypatch.setenv("YANDEX_FOLDER_ID", "folder")
    monkeypatch.setenv("YANDEX_MODEL", "test-model")
    monkeypatch.setenv("YANDEX_RPM", "6")
    trainer = configured_trainer()

    def post(url, *, headers, json: dict, timeout):
        assert url == ENDPOINT and timeout in (10, 30)
        assert headers["Authorization"] == "Api-Key fixture"
        assert json["model"] == "gpt://folder/test-model"
        data = loads(json["messages"][1]["content"])
        if json["max_tokens"] == 8:
            assert data == {"question": "Почему?"}
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={"choices": [{"message": {"content": "CHESS"}}]},
            )
        assert data == {"question": "Почему?", "move": {"san": "e4"}}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "Ответ Рока"}}]},
        )

    loads = json.loads
    monkeypatch.setattr(httpx, "post", post)
    evidence = {
        "metadata": {"white": "Private name"},
        "presentation": {"voice": "Кратко."},
        "move": {"san": "e4"},
    }
    for _ in range(3):
        assert trainer.explain(evidence, "Почему?").explanation == "Ответ Рока"
    with pytest.raises(RuntimeError, match="лимит"):
        trainer.explain(evidence, "Почему?")


def test_missing_credentials(monkeypatch):
    monkeypatch.setenv("YANDEX_API_KEY", "")
    assert configured_trainer() is None


def test_qwen_uses_direct_generation():
    from src.yandex_trainer import YandexTrainer

    qwen = YandexTrainer("fixture", "folder", "qwen3.6-35b-a3b")
    assert qwen.generation_options()["reasoning_effort"] == "none"
    pro = YandexTrainer("fixture", "folder", "yandexgpt-5.1")
    assert "reasoning_effort" not in pro.generation_options()
