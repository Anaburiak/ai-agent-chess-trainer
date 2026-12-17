from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ply: int = Field(ge=1)
    move_number: int = Field(ge=1)
    color: Literal["white", "black"]
    san: str
    uci: str
    fen_before: str
    fen_after: str
    comment: str | None = None
    clock_seconds: float | None = Field(default=None, ge=0)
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
    analysis_status: Literal["success", "needs_manual", "error"] | None = None

    @model_validator(mode="after")
    def validate_analysis_status(self) -> Self:
        if self.analysis_status == "success" and (
            self.classification is None or self.cpl is None
        ):
            raise ValueError("Successful analysis requires classification and CPL")
        return self
