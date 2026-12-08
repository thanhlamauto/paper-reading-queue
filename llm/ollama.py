"""A local model served by Ollama: free and offline, slower than Gemini."""
import json

import httpx
from django.conf import settings

from .base import LLMError, LLMRateLimited


class OllamaService:
    def __init__(self, url: str | None = None, model: str | None = None):
        self.url = (url or settings.OLLAMA_URL).rstrip("/")
        self.model = model or settings.OLLAMA_MODEL

    def _chat(self, prompt: str, fmt=None) -> str:
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}], "stream": False}
        if fmt is not None:
            body["format"] = fmt
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=600)
        except httpx.HTTPError as exc:
            raise LLMError(f"Cannot reach Ollama at {self.url}: {exc}") from exc
        if r.status_code == 429:
            raise LLMRateLimited("Ollama is busy")
        if r.status_code >= 400:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:200]}")
        return r.json()["message"]["content"]

    def complete_json(self, prompt: str, schema: dict, *, pdf_text: str | None = None) -> dict:
        full = prompt if pdf_text is None else f"{prompt}\n\n{pdf_text}"
        try:
            return json.loads(self._chat(full, fmt=schema))
        except json.JSONDecodeError as exc:
            raise LLMError("Ollama returned text that is not JSON") from exc

    def complete_text(self, prompt: str) -> str:
        return self._chat(prompt)
