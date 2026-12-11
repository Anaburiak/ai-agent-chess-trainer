from pydantic import BaseModel, model_validator
from typing_extensions import Self

from .knowledge_metadata import KnowledgeMetaData


class Knowledge(BaseModel):
    chunk_id: str
    text: str
    metadata: KnowledgeMetaData

    @model_validator(mode="after")
    def validate_fields(self) -> Self:
        if not self.text.strip():
            raise ValueError("Text cannot be empty")
        if not self.chunk_id:
            raise ValueError("Chunk ID cannot be None")
        if not self.metadata.url:
            raise ValueError("URL cannot be empty")
        if not self.metadata.section:
            raise ValueError("Section cannot be empty")
        if not self.metadata.topic:
            raise ValueError("Field cannot be empty")
        return self


"""- chunk_id не пустой;
- text после strip() не пустой;
- metadata.url не пустой;
- metadata.section не пустой;
- metadata.topic не пустой."""

"""schemas.py
- Содержит Pydantic-модель для учебного документа или chunk.
- Проверяет обязательные поля.
- Не допускает пустой текст и пустой URL."""
