"""Журнал вызовов агентов и инструментов. Ключи и заголовки авторизации не пишем."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from src.lyceum.store import Home, redact


def record(
    home: Home,
    *,
    agent: str,
    event: str,
    status: str = "ok",
    error: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    detail: str = "",
) -> None:
    home.ensure()
    row = {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "agent": agent,
        "event": event,
        "status": status,
        "error": redact(error, 220),
        "prompt_tokens": int(prompt_tokens or 0),
        "completion_tokens": int(completion_tokens or 0),
        "detail": redact(detail, 240),
    }
    with home.audit_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
