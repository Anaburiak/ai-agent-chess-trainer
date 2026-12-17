"""Диалоги учебного стола. Переживают перезапуск: это файл, не память процесса."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from src.lyceum.store import Home, read_json, write_json

EMPTY = {"dialogs": []}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(home: Home) -> dict:
    data = read_json(home.dialogs_path, EMPTY)
    data.setdefault("dialogs", [])
    return data


def _save(home: Home, data: dict) -> None:
    write_json(home.dialogs_path, data)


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
    data = _load(home)
    dialog = {
        "id": str(uuid4()),
        "title": "Новый диалог",
        "at": _now(),
        "messages": [],
    }
    data["dialogs"].insert(0, dialog)
    _save(home, data)
    return dialog


def get_dialog(home: Home, dialog_id: str) -> dict:
    for dialog in _load(home)["dialogs"]:
        if dialog["id"] == dialog_id:
            return dialog
    raise KeyError("Нет такого диалога.")


def append_turn(home: Home, dialog_id: str, turn: dict) -> dict:
    data = _load(home)
    for dialog in data["dialogs"]:
        if dialog["id"] != dialog_id:
            continue
        if dialog["title"] == "Новый диалог" and turn.get("question"):
            dialog["title"] = turn["question"][:48]
        dialog["messages"].append(turn)
        dialog["at"] = _now()
        _save(home, data)
        return dialog
    raise KeyError("Нет такого диалога.")


def delete_dialog(home: Home, dialog_id: str) -> None:
    data = _load(home)
    kept = [row for row in data["dialogs"] if row["id"] != dialog_id]
    if len(kept) == len(data["dialogs"]):
        raise KeyError("Нет такого диалога.")
    data["dialogs"] = kept
    _save(home, data)
