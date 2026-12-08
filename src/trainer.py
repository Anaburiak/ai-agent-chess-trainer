"""Interface owned jointly by the analysis and teaching components."""

from typing import Protocol

from pydantic import BaseModel, Field

from src.service import critical


class Exercise(BaseModel):
    fen: str
    question: str
    expected: list[str] = Field(min_length=1, max_length=64)


class Lesson(BaseModel):
    explanation: str
    recommendations: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    exercise: Exercise | None = None


class Trainer(Protocol):
    def explain(self, evidence: dict, question: str) -> Lesson: ...


def evidence(game, rows, ply):
    if not 1 <= ply <= len(rows):
        raise ValueError("Выберите проанализированный ход")
    return {
        "schema_version": 1,
        "presentation": {
            "name": "Рок",
            "voice": "Коротко назови решение, покажи вариант и предложи проверить ответ соперника. "
            "Допустима лёгкая ирония о позиции. Уважай игрока. Опирайся на переданный анализ.",
        },
        "game_id": game["game_id"],
        "metadata": game["metadata"],
        "initial_fen": game["initial_fen"],
        "history": [m["uci"] for m in rows[: ply - 1]],
        "move": rows[ply - 1],
        "critical_plies": critical(rows),
    }
