from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator
from typing_extensions import Self

from src.models.game_metadata import GameMetaData
from src.models.move import Move


class Example(BaseModel):
    game_id: UUID = Field(default_factory=uuid4)
    metadata: GameMetaData
    moves: list[Move] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ply(self) -> Self:
        for index, move in enumerate(self.moves, 1):
            if move.ply != index:
                raise ValueError("Ply must be consecutive")
        return self
