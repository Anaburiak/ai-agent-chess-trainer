from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing_extensions import Self

from .game_metadata import GameMetaData
from .move import Move


class GameReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    game_id: UUID = Field(default_factory=lambda: uuid4())
    metadata: GameMetaData
    moves: list[Move] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ply(self) -> Self:
        for i in range(1, len(self.moves) + 1):
            if self.moves[i - 1].ply != i:
                raise ValueError("Ply must be consecutive")
        return self
