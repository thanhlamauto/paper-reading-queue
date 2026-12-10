"""Gemini API through the google-genai SDK. The key comes from GEMINI_API_KEY."""
import json

from django.conf import settings

from .base import LLMError, LLMQuotaExhausted, LLMRateLimited


class GeminiService:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        from google import genai

        key = api_key or settings.GEMINI_API_KEY
        if not key:
            raise LLMError("GEMINI_API_KEY is not set. Add it to your .env file.")
        from google.genai import types

        # A hung call would hold one of the two worker slots until the 30-minute job limit; give up after 3 minutes.
        self.client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=180_000))
        self.model = model or settings.GEMINI_MODEL
        # Free-tier quotas are per model, so when the main model's day is used up the next one still answers.
        self.models = [self.model] + ([] if model else [m for m in settings.GEMINI_FALLBACK_MODELS if m != self.model])

    def _generate(self, contents, config):
        from google.genai import errors

        last: LLMError | None = None
        for name in self.models:
            if _spent(name):
                continue
            try:
                return self.client.models.generate_content(model=name, contents=contents, config=config)
            except errors.APIError as exc:
                if getattr(exc, "code", None) != 429:
                    raise LLMError(str(exc)) from exc
                if not _is_daily(str(exc)):
                    raise LLMRateLimited(str(exc)) from exc
                _mark_spent(name)
                last = LLMQuotaExhausted(str(exc))
        raise last or LLMQuotaExhausted("Today's model quota is used up for " + ", ".join(self.models))

    def complete_json(self, prompt: str, schema: dict, *, pdf_text: str | None = None) -> dict:
        from google.genai import types

        contents = [prompt] if pdf_text is None else [prompt, pdf_text]
        config = types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=schema)
        response = self._generate(contents, config)
        try:
            return json.loads(response.text)
        except (TypeError, json.JSONDecodeError) as exc:
            raise LLMError("Gemini returned text that is not JSON") from exc

    def complete_text(self, prompt: str) -> str:
        return self._generate([prompt], None).text or ""


def _is_daily(message: str) -> bool:
    """A per-day quota (not a per-minute one): waiting a minute and retrying only burns more calls."""
    m = message.lower()
    return "perday" in m or "per day" in m or "requests_per_day" in m


def _key(name: str) -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    # Gemini's daily quotas reset at midnight Pacific time.
    return f"gemini-spent:{name}:{datetime.now(ZoneInfo('America/Los_Angeles')).date()}"


def _spent(name: str) -> bool:
    from django.core.cache import cache

    return bool(cache.get(_key(name)))


def _mark_spent(name: str) -> None:
    from django.core.cache import cache

    cache.set(_key(name), True, 60 * 60 * 25)
