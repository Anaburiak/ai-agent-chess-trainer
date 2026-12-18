"""Bounded, tool-free review of suspicious user requests."""

import asyncio
from collections import OrderedDict
from hashlib import sha256
from time import monotonic

import httpx

from src.chat_cache import ZERO_USAGE
from src.lyceum.audit import record
from src.lyceum.store import redact

CACHE_LIMIT = 256
CACHE_TTL_SECONDS = 15 * 60
UNAVAILABLE = (
    "Не удалось безопасно проверить запрос. Переформулируй его или повтори позже."
)


class SecurityJudge:
    def __init__(self):
        self._cache = OrderedDict()
        self._lock = asyncio.Lock()

    async def check(self, question, provider, home, *, study=False):
        """Return a verdict and actual token usage; never cache a failed check."""
        scope = "study" if study else "board"
        digest = sha256(question.strip().encode("utf-8")).digest()
        key = (scope, getattr(provider, "judge_model", None), digest)

        def audit(status, usage, *, detail="", error=""):
            if home is not None:
                record(
                    home,
                    agent="security_judge",
                    event="assess_request",
                    status=status,
                    detail=f"{scope} {detail}".strip(),
                    error=error,
                    **usage,
                )

        usage = dict(ZERO_USAGE)
        if redact(question, 2000) != question:
            audit("blocked", usage, detail="credentials")
            return False, usage
        try:
            async with asyncio.timeout(12), self._lock:
                if provider is None or not hasattr(provider, "assess_request"):
                    raise RuntimeError("No security provider")
                cached = self._cache.get(key)
                if cached and monotonic() < cached[1]:
                    self._cache.move_to_end(key)
                    allowed = cached[0]
                    audit("ok" if allowed else "blocked", usage, detail="cache")
                    return allowed, usage

                label, usage = await asyncio.to_thread(
                    provider.assess_request, question, study=study
                )
                if label not in {"A", "B"}:
                    raise ValueError("Invalid security verdict")
                allowed = label == "A"
                self._cache[key] = (allowed, monotonic() + CACHE_TTL_SECONDS)
                self._cache.move_to_end(key)
                if len(self._cache) > CACHE_LIMIT:
                    self._cache.popitem(last=False)
                audit("ok" if allowed else "blocked", usage, detail="model")
                return allowed, usage
        except (
            TimeoutError,
            httpx.HTTPError,
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
        ) as error:
            audit("error", usage, error=type(error).__name__)
            raise RuntimeError(UNAVAILABLE) from None
