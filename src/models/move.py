from typing import Literal

from pydantic import BaseModel, Field, ConfigDict, model_validator
from typing_extensions import Self


class Move(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ply: int = Field(ge=1)
    move_number: int = Field(ge=1)
    color: Literal["white", "black"]
    san: str
    uci: str
    fen_before: str
    fen_after: str
    # eval_before_cp: int
    # eval_after_cp: int
    cpl: int | None = Field(default=None, ge=0)
    best_move_uci: str | None = None
    best_move_san: str | None = None
    classification: Literal[
        "Хороший ход",
        "Неточность",
        "Ошибка",
        "Зевок",
        "Неизвестно"
    ] | None = Field(default=None)
    analysis_status: Literal["success", "needs_manual", "error"]   # Успешно проанализировано

    @model_validator(mode="after")
    def validate_analysis_status(self) -> Self:
        if self.cpl is None or self.classification is None and self.analysis_status == 'success':
            raise ValueError("Successful analysis although obligatory field is not filled")
        return self

