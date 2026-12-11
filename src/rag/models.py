"""Один фрагмент учебника. Цитата и адрес хранятся вместе, чтобы ссылку нельзя было потерять."""

from pydantic import BaseModel, model_validator
from typing_extensions import Self


class KnowledgeMetaData(BaseModel):
    source: str
    url: str
    section: str
    topic: str
    language: str = "en"

    @model_validator(mode="after")
    def required_citation(self) -> Self:
        if not self.url.strip():
            raise ValueError("URL cannot be empty")
        if not self.section.strip():
            raise ValueError("Section cannot be empty")
        if not self.topic.strip():
            raise ValueError("Topic cannot be empty")
        return self


class Knowledge(BaseModel):
    chunk_id: str
    text: str
    metadata: KnowledgeMetaData

    @model_validator(mode="after")
    def required_text(self) -> Self:
        if not self.text.strip():
            raise ValueError("Text cannot be empty")
        if not self.chunk_id.strip():
            raise ValueError("Chunk ID cannot be empty")
        return self
