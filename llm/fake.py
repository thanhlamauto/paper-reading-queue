"""Deterministic stand-in used by tests and offline demos."""
from __future__ import annotations

from .base import LLMError


class FakeLLM:
    _installed: "FakeLLM | None" = None

    def __init__(self, responses: dict[str, dict | str] | None = None):
        self.responses = responses or {}
        self.prompts: list[str] = []

    @classmethod
    def install(cls, responses: dict[str, dict | str]) -> "FakeLLM":
        cls._installed = cls(responses)
        return cls._installed

    @classmethod
    def reset(cls) -> None:
        cls._installed = None

    @classmethod
    def current(cls) -> "FakeLLM":
        if cls._installed is None:
            cls._installed = cls()
        return cls._installed

    def _match(self, prompt: str):
        self.prompts.append(prompt)
        for key, value in self.responses.items():
            if key in prompt:
                return value() if callable(value) else value
        raise LLMError("FakeLLM has no response for this prompt")

    def complete_json(self, prompt: str, schema: dict, *, pdf_text: str | None = None) -> dict:
        return self._match(prompt)

    def complete_text(self, prompt: str) -> str:
        return self._match(prompt)
