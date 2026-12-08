"""Gemini API through the google-genai SDK. The key comes from GEMINI_API_KEY."""
import json

from django.conf import settings

from .base import LLMError, LLMRateLimited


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

    def _generate(self, contents, config):
        from google.genai import errors

        try:
            return self.client.models.generate_content(model=self.model, contents=contents, config=config)
        except errors.APIError as exc:
            if getattr(exc, "code", None) == 429:
                raise LLMRateLimited(str(exc)) from exc
            raise LLMError(str(exc)) from exc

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
