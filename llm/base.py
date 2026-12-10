"""One interface for every language model the system uses (LLM Service actor)."""
from typing import Protocol


class LLMError(Exception):
    """The model could not give a usable answer."""


class LLMRateLimited(LLMError):
    """The provider asked us to slow down (HTTP 429)."""


class LLMQuotaExhausted(LLMRateLimited):
    """The day's quota is used up for every model we may use: retrying soon won't help."""


class LLMService(Protocol):
    def complete_json(self, prompt: str, schema: dict, *, pdf_text: str | None = None) -> dict: ...

    def complete_text(self, prompt: str) -> str: ...
