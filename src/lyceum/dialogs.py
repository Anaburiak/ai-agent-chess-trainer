"""Диалоги учебного стола. Переживают перезапуск: это файл, не память процесса."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from threading import RLock
from uuid import UUID, uuid4

from src.lyceum.store import Home, read_json, write_json

EMPTY = {"dialogs": []}
DEFAULT_TITLE = "Новый диалог"
_lock = RLock()


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(home: Home) -> dict:
    with _lock:
        data = read_json(home.dialogs_path, EMPTY)
        data.setdefault("dialogs", [])
        return data


@contextmanager
def _edit(home: Home):
    with _lock:
        data = _load(home)
        yield data
        write_json(home.dialogs_path, data)


def _find(data: dict, dialog_id: str) -> dict:
    for dialog in data["dialogs"]:
        if dialog["id"] == dialog_id:
            return dialog
    raise KeyError("Нет такого диалога.")


def list_dialogs(home: Home) -> list[dict]:
    rows = []
    for dialog in _load(home)["dialogs"]:
        rows.append(
            {
                "id": dialog["id"],
                "title": dialog["title"],
                "at": dialog["at"],
                "messages": len(dialog["messages"]),
            }
        )
    return rows


def create_dialog(home: Home) -> dict:
    dialog = {
        "id": str(uuid4()),
        "title": DEFAULT_TITLE,
        "at": _now(),
        "messages": [],
    }
    with _edit(home) as data:
        data["dialogs"].insert(0, dialog)
    return dialog


def get_dialog(home: Home, dialog_id: str) -> dict:
    return _find(_load(home), dialog_id)


def rename_dialog(home: Home, dialog_id: str, title: str) -> dict:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise ValueError("Введите название диалога.")
    with _edit(home) as data:
        dialog = _find(data, dialog_id)
        dialog["title"] = cleaned
        dialog["custom_title"] = True
        dialog["at"] = _now()
    return dialog


def append_turn(home: Home, dialog_id: str, turn: dict) -> dict:
    with _edit(home) as data:
        dialog = _find(data, dialog_id)
        if (
            dialog["title"] == DEFAULT_TITLE
            and not dialog.get("custom_title")
            and turn.get("question")
        ):
            dialog["title"] = turn["question"][:48]
        dialog["messages"].append(turn)
        dialog["at"] = _now()
    return dialog


def delete_dialog(home: Home, dialog_id: str) -> None:
    with _edit(home) as data:
        dialog = _find(data, dialog_id)
        exchange = home.exchange.resolve()
        folder = (exchange / str(UUID(dialog_id))).resolve()
        if folder.parent == exchange and folder.is_dir():
            for filename in ("librarian.md", "archivist.md", "coach.md"):
                (folder / filename).unlink(missing_ok=True)
            if not any(folder.iterdir()):
                folder.rmdir()
        data["dialogs"].remove(dialog)
