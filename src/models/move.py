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
    cpl: int | None = Field(default=None, ge=0)
    classification: (
        Literal[
            "Хороший ход",
            "Неточность",
            "Ошибка",
            "Зевок",
            "Неизвестно",
            "Требуется отдельная обработка",
            "Лучший ход",
            "Пропущенный мат",
            "Допущен мат",
            "Уход от мата",
            "Форсированный мат",
            "Ничья",
        ]
        | None
    ) = None
    best_move_uci: str | None = Field(default=None)
    best_move_san: str | None = Field(default=None)
