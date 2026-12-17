"""Файлы учебного стола. Секреты в журнал не попадают."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_HOME = ROOT / "data" / "local" / "lyceum"
CORPUS_DIR = ROOT / "data" / "knowledge" / "lyceum"

_SECRET = re.compile(
    r"(?i)(api[-_ ]?key|bearer|secret|password|token|authorization)\s*[:=]\s*\S+"
)
_KEY_VALUE = re.compile(r"(?i)\b(sk-|AQVN)[A-Za-z0-9_\-]{6,}")


def redact(text: str, limit: int = 400) -> str:
    cleaned = _SECRET.sub(r"\1: [скрыто]", text or "")
    cleaned = _KEY_VALUE.sub("[скрыто]", cleaned)
    return cleaned[:limit]


def read_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return json.loads(json.dumps(default))
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


class Home:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_HOME
        self.memory_path = self.root / "memory.json"
        self.dialogs_path = self.root / "dialogs.json"
        self.audit_path = self.root / "audit.jsonl"
        self.exchange = self.root / "exchange"

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.exchange.mkdir(parents=True, exist_ok=True)
