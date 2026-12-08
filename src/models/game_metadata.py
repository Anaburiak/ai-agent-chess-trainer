from pydantic import BaseModel, Field


class GameMetaData(BaseModel):
    white: str | None
    black: str | None
    white_elo: int | None = Field(default=None)
    black_elo: int | None = Field(default=None)
    result: str
    eco: str | None = Field(default=None)
    source: str | None = Field(default=None)
    date: str | None = Field(default=None)
    event: str | None = Field(default=None)
