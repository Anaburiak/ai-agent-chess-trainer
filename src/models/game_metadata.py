from pydantic import BaseModel, ConfigDict


class GameMetaData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    white: str | None = "Unknown"
    black: str | None = "Unknown"
    white_elo: int | None = None
    black_elo: int | None = None
    result: str
    eco: str | None = "Unknown"
    source: str | None = "Unknown"
    date: str | None = "Unknown"
    event: str | None = "Unknown"
    time_control: str | None = None
    initial_comment: str | None = None
