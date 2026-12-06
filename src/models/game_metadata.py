from pydantic import BaseModel, Field


class GameMetaData(BaseModel):
    white: str | None
    black: str | None
    white_elo: int | None = Field(default=None)
    black_elo: int | None = Field(default=None)
    result: str
    eco: str = Field(default=None)
    source: str = Field(default=None)
    date: str = Field(default=None)
    event: str = Field(default=None)
