from pydantic import BaseModel, ConfigDict, Field


class GameMetaData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    white: str | None = Field(default="Unknown")
    black: str | None = Field(default="Unknown")
    white_elo: int | None = Field(default=None)
    black_elo: int | None = Field(default=None)
    result: str
    eco: str | None = Field(default="Unknown")
    source: str | None = Field(default="Unknown")
    date: str | None = Field(default="Unknown")
    event: str | None = Field(default="Unknown")
