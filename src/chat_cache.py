"""Local social replies and bounded reuse of the last chess answer."""

import re
from dataclasses import dataclass
from time import monotonic

ZERO_USAGE = {"prompt_tokens": 0, "completion_tokens": 0}
REPLY_TTL_SECONDS = 15 * 60

SOCIAL_REPLIES = {
    "привет": "Привет! Какой ход разберём?",
    "приветик": "Привет! Какой ход разберём?",
    "приветики": "Привет! Какой ход разберём?",
    "приветствую": "Привет! Какой ход разберём?",
    "здравствуй": "Привет! Какой ход разберём?",
    "здравствуйте": "Здравствуйте! Какой ход разберём?",
    "здарова": "Привет! Какой ход разберём?",
    "доброе утро": "Доброе утро! Какой ход разберём?",
    "добрый день": "Добрый день! Какой ход разберём?",
    "добрый вечер": "Добрый вечер! Какой ход разберём?",
    "пока": "До встречи!",
    "до встречи": "До встречи!",
    "до свидания": "До свидания!",
    "спасибо": "Пожалуйста!",
    "спасибо большое": "Пожалуйста!",
    "большое спасибо": "Пожалуйста!",
    "благодарю": "Пожалуйста!",
    "спс": "Пожалуйста!",
    "спасибо пока": "Пожалуйста. До встречи!",
    "как дела": "Всё в порядке. Готов разбирать шахматы.",
    "понял": "Хорошо.",
    "поняла": "Хорошо.",
    "ясно": "Хорошо.",
    "ок": "Хорошо.",
    "окей": "Хорошо.",
    "хорошо": "Хорошо.",
    "hi": "Hi! Which move shall we look at?",
    "hello": "Hello! Which move shall we look at?",
    "thanks": "You're welcome!",
    "thank you": "You're welcome!",
    "bye": "See you!",
}
SOCIAL_PHRASE = re.compile(
    "(?:"
    + "|".join(map(re.escape, sorted(SOCIAL_REPLIES, key=len, reverse=True)))
    + r")(?= |$)"
)
CONTEXTUAL_FOLLOW_UP = re.compile(
    r"^(?:а |и )?(?:почему(?: так)?$|почему (?:он|она|они|это|так)\b|зачем$|как$|"
    r"что дальше\b|что за\b|а если\b|если\b|ещ[её]\b|продолж\w*\b|"
    r"повтор\w*\b|перефраз\w*\b|подробнее\b|поподробнее\b|дальше\b)"
)
REFINEMENT_REQUEST = re.compile(
    r"\b(?:ещ[её] раз|другими словами|по другому|покороче|поподробнее)\b"
)


def local_reply(question: str) -> str | None:
    words = re.findall(r"[^\W_]+", question.casefold())
    phrases = " ".join(word for word in words if word != "рок")
    reply = None
    offset = 0
    while offset < len(phrases):
        match = SOCIAL_PHRASE.match(phrases, offset)
        if match is None:
            return None
        reply = SOCIAL_REPLIES[match[0]]
        offset = match.end() + 1
    return reply


def repeatable_question(question: str) -> bool:
    words = " ".join(re.findall(r"[^\W_]+", question.casefold()))
    return (
        bool(words)
        and not CONTEXTUAL_FOLLOW_UP.search(words)
        and not REFINEMENT_REQUEST.search(words)
    )


@dataclass(frozen=True)
class CachedTurn:
    request_key: tuple
    turn: dict
    expires_at: float

    @classmethod
    def save(cls, request_key: tuple, turn: dict):
        return cls(request_key, turn, monotonic() + REPLY_TTL_SECONDS)

    def replay(self, request_key: tuple, question: str) -> dict | None:
        if self.request_key != request_key or monotonic() >= self.expires_at:
            return None
        return {
            **self.turn,
            "question": question,
            "usage": dict(ZERO_USAGE),
            "cached": True,
        }


def chess_history(turns: list[dict]) -> list[dict]:
    result = []
    for turn in turns:
        if turn.get("small_talk"):
            continue
        if (
            turn.get("cached")
            and result
            and turn["question"].strip() == result[-1]["question"].strip()
            and all(
                turn[field] == result[-1][field] for field in ("answer", "fen", "ply")
            )
        ):
            continue
        result.append(turn)
    return result
