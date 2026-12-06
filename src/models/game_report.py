import os
import sys
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from typing_extensions import Self

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from uuid import uuid4

from src.models.game_metadata import GameMetaData
from src.models.move import Move


class Example(BaseModel):
    game_id: UUID = Field(default_factory=lambda: uuid4())
    metadata: GameMetaData
    moves: list[Move] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ply(self) -> Self:
        if self.moves == None:
            raise ValueError("Moves list cannot be empty")
        for i, move in enumerate(self.moves, start=1):
            print(i, move, len(self.moves))
            if self.moves[i - 1].ply != i:
                raise ValueError("Ply must be consecutive")
        return self
