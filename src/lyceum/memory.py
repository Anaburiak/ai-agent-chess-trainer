"""Долгая память пользователя. Запись проходит только через подтверждение."""

from __future__ import annotations

from datetime import UTC, datetime
from functools import wraps
from threading import RLock
from uuid import uuid4

from src.lyceum.store import Home, read_json, write_json

EMPTY = {"facts": [], "pending": []}
_lock = RLock()


def _locked(operation):
    @wraps(operation)
    def run(*args, **kwargs):
        with _lock:
            return operation(*args, **kwargs)

    return run


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(home: Home) -> dict:
    data = read_json(home.memory_path, EMPTY)
    data.setdefault("facts", [])
    data.setdefault("pending", [])
    return data


def _save(home: Home, data: dict) -> None:
    write_json(home.memory_path, data)


@_locked
def facts(home: Home) -> list[dict]:
    return list(_load(home)["facts"])


@_locked
def pending(home: Home) -> list[dict]:
    return list(_load(home)["pending"])


@_locked
def propose(home: Home, kind: str, text: str, *, habit: str | None = None) -> dict:
    """Кладёт запрос. Файл фактов не меняет."""
    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValueError("Нечего запоминать.")
    if len(cleaned) > 500:
        raise ValueError("Факт длиннее 500 символов.")
    data = _load(home)
    item = {"id": str(uuid4()), "kind": kind, "text": cleaned, "at": _now()}
    if habit:
        for action in data["pending"]:
            if action.get("habit") == habit:
                return action
        item["habit"] = habit
    data["pending"].append(item)
    _save(home, data)
    return item


@_locked
def confirm(home: Home, action_id: str, accept: bool) -> dict:
    """Единственное место, где факт появляется или вся память стирается."""
    data = _load(home)
    item = next((row for row in data["pending"] if row["id"] == action_id), None)
    if item is None:
        raise ValueError("Нет такого запроса на подтверждение.")
    data["pending"] = [row for row in data["pending"] if row["id"] != action_id]
    saved = None
    if accept and item["kind"] == "remember":
        saved = {"id": str(uuid4()), "text": item["text"], "at": _now()}
        if habit := item.get("habit"):
            saved["habit"] = habit
            existing = next(
                (row for row in data["facts"] if row.get("habit") == habit), None
            )
            if existing is not None:
                saved = existing
        if saved not in data["facts"]:
            data["facts"].append(saved)
    elif accept and item["kind"] == "forget_all":
        data["facts"] = []
    elif accept:
        raise ValueError("Неизвестное действие.")
    _save(home, data)
    return {"accepted": bool(accept), "fact": saved, "kind": item["kind"]}


@_locked
def update_fact(home: Home, fact_id: str, text: str) -> dict:
    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValueError("Пустой факт не сохраняю.")
    if len(cleaned) > 500:
        raise ValueError("Факт длиннее 500 символов.")
    data = _load(home)
    for row in data["facts"]:
        if row["id"] == fact_id:
            row["text"] = cleaned
            row["at"] = _now()
            _save(home, data)
            return row
    raise ValueError("Нет такого факта.")


@_locked
def delete_fact(home: Home, fact_id: str) -> None:
    data = _load(home)
    kept = [row for row in data["facts"] if row["id"] != fact_id]
    if len(kept) == len(data["facts"]):
        raise ValueError("Нет такого факта.")
    data["facts"] = kept
    _save(home, data)
