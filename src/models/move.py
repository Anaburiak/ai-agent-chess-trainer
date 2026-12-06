from typing import Literal

from pydantic import BaseModel, Field


class Move(BaseModel):
    ply: int = Field(ge=1)
    move_number: int = Field(ge=1)
    color: Literal["white", "black"]
    san: str
    uci: str
    fen_before: str
    fen_after: str
    cpl: int | None = Field(ge=0)
    classification: Literal[
        "Хороший ход",
        "Неточность",
        "Ошибка",
        "Зевок",
        "Неизвестно",
        "Требуется отдельная обработка",
        None,
    ]
    best_move_uci: str = Field(default=None)
    best_move_san: str = Field(default=None)
