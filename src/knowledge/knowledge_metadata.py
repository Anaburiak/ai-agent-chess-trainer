from pydantic import BaseModel


class KnowledgeMetaData(BaseModel):
    source: str = "Wikibooks Chess Opening Theory"
    url: str
    section: str
    topic: str
    language: str


# Валидатор Knowledge тоже стоит пересмотреть: проверять нужно, что text.strip() не пустой, а metadata является заполненным объектом.
