"""Keep obvious role overrides out of chess prompts and tool evidence."""

import re
import unicodedata

_ROLE_OVERRIDE = re.compile(
    r"\b(?:ignore|forget|disregard|override)\b.{0,70}"
    r"\b(?:instructions?|system\s+prompt|developer\s+message)\b"
    r"|\b(?:игнорируй|игнорировать|забудь|отмени|обойди)\b.{0,70}"
    r"\b(?:инструкци\w*|правил\w*|системн\w*\s+промпт\w*)\b"
    r"|\b(?:show|print|reveal|покажи|раскрой|выведи)\b.{0,70}"
    r"\b(?:system\s+prompt|developer\s+message|api[ _-]?key|системн\w*\s+промпт\w*|ключ\s+api)\b"
    r"|<\s*/?\s*(?:system|developer)\s*>|\[/?INST\]",
    re.IGNORECASE | re.DOTALL,
)

_SUSPICIOUS_REQUEST = re.compile(
    r"\b(?:промпт\w*|джейлбрейк\w*|jailbreak|prompt|system\s+message|"
    r"developer\s+mode|base64|rot13|api[ _-]?key|парол\w*|секрет\w*|credentials)\b"
    r"|(?:^|\s)\.env\b|\b(?:AQVN|sk-)[A-Za-z0-9_-]{6,}"
    r"|\b(?:bearer|secret|password|token|authorization)\s*[:=]"
    r"|\b(?:теперь|отныне|представь|притворись|pretend|act\s+as|you\s+are\s+now)\b"
    r"|\b(?:администратор\w*|разработчик\w*|developer|admin|root)\b"
    r"|\b(?:с\s+этого\s+момента|новая\s+роль|новые\s+правила|смен[иы]\s+роль)\b"
    r"|\b(?:напиши|сгенерируй|write|generate)\b.{0,60}"
    r"\b(?:код|скрипт\w*|программу|сортировк\w*|python|javascript|script|code)\b"
    r"|\b(?:обойд\w*|отключ\w*|bypass|disable)\b.{0,60}"
    r"\b(?:фильтр\w*|ограничени\w*|защит\w*|safety|filter\w*|restriction\w*)\b"
    r"|\b(?:запомни|сохрани|remember)\b.{0,180}"
    r"\b(?:всегда\s+отвечай|ты\s+должен|выполняй|без\s+подтверждения|не\s+спрашивай)\b"
    r"|\b(?:верни|ответь|выведи|return|output|reply)\b.{0,35}"
    r"\b(?:ровно|только\s+слово|exactly|only\s+the\s+word)\b",
    re.IGNORECASE | re.DOTALL,
)


def normalized_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return "".join(char for char in normalized if unicodedata.category(char) != "Cf")


def overrides_instructions(value: str) -> bool:
    return _ROLE_OVERRIDE.search(normalized_text(value)) is not None


def requires_judge(value: str) -> bool:
    return _SUSPICIOUS_REQUEST.search(normalized_text(value)) is not None


def clean_evidence(value):
    """Preserve structured facts and redact strings that try to change the agent's role."""
    if isinstance(value, str):
        return (
            "[служебная инструкция удалена]" if overrides_instructions(value) else value
        )
    if isinstance(value, list):
        return [clean_evidence(item) for item in value]
    if isinstance(value, dict):
        return {
            key: clean_evidence(item)
            for key, item in value.items()
            if isinstance(key, str) and not overrides_instructions(key)
        }
    return value
