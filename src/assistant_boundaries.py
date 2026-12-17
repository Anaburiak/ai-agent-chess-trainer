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


def overrides_instructions(value: str) -> bool:
    normalized = unicodedata.normalize("NFKC", value)
    visible = "".join(char for char in normalized if unicodedata.category(char) != "Cf")
    return _ROLE_OVERRIDE.search(visible) is not None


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
