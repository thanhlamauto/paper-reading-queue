import pytest

from llm import retry as retry_mod
from llm.base import LLMError, LLMRateLimited
from llm.factory import get_llm
from llm.fake import FakeLLM
from llm.retry import with_retry

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(retry_mod.time, "sleep", lambda s: None)


def test_factory_returns_fake_in_tests():
    assert isinstance(get_llm(), FakeLLM)


def test_fake_matches_prompt_substring():
    FakeLLM.install({"summarize": {"ok": True}})
    assert get_llm().complete_json("please summarize this", SCHEMA) == {"ok": True}
    with pytest.raises(LLMError):
        get_llm().complete_json("unrelated", SCHEMA)


def test_retry_succeeds_on_third_try():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise LLMRateLimited("429")
        return {"ok": True}

    assert with_retry(flaky, schema=SCHEMA) == {"ok": True}
    assert len(calls) == 3


def test_retry_gives_up_after_three():
    def always():
        raise LLMRateLimited("429")

    with pytest.raises(LLMError, match="after 3 attempts"):
        with_retry(always, schema=SCHEMA)


def test_invalid_json_against_schema_is_retried():
    answers = iter([{"ok": "not-a-bool"}, {"wrong": 1}, {"ok": False}])
    assert with_retry(lambda: next(answers), schema=SCHEMA) == {"ok": False}


def _gemini_with(monkeypatch, responses, fallbacks=("gemini-lite",)):
    """A GeminiService whose API answers from `responses`: model name -> list of results or exceptions."""
    from types import SimpleNamespace

    from django.core.cache import cache
    from google.genai import errors

    from llm import gemini

    cache.clear()
    monkeypatch.setattr("django.conf.settings.GEMINI_API_KEY", "test", raising=False)
    monkeypatch.setattr("django.conf.settings.GEMINI_MODEL", "gemini-main", raising=False)
    monkeypatch.setattr("django.conf.settings.GEMINI_FALLBACK_MODELS", list(fallbacks), raising=False)
    calls = []

    def generate_content(model, contents, config):
        calls.append(model)
        out = responses[model].pop(0)
        if isinstance(out, int):
            raise errors.APIError(out, {"error": {"message": "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier"
                                                  if out == 429 else "unavailable"}})
        return SimpleNamespace(text=out)

    svc = gemini.GeminiService()
    svc.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    return svc, calls


def test_daily_quota_moves_to_the_fallback_model_and_remembers(monkeypatch):
    svc, calls = _gemini_with(monkeypatch, {"gemini-main": [429], "gemini-lite": ['{"ok": true}', '{"ok": true}']})
    assert svc.complete_json("q", SCHEMA) == {"ok": True}
    assert svc.complete_json("q", SCHEMA) == {"ok": True}
    assert calls == ["gemini-main", "gemini-lite", "gemini-lite"]  # the spent model is skipped for the rest of the day


def test_daily_quota_everywhere_is_not_retried(monkeypatch):
    from llm.base import LLMQuotaExhausted

    svc, calls = _gemini_with(monkeypatch, {"gemini-main": [429], "gemini-lite": [429]})
    with pytest.raises(LLMQuotaExhausted):
        with_retry(lambda: svc.complete_json("q", SCHEMA), schema=SCHEMA)
    assert calls == ["gemini-main", "gemini-lite"]


def test_quota_message_tells_the_reader_what_to_do(db, monkeypatch):
    from cards import answer
    from llm.base import LLMQuotaExhausted

    assert "tomorrow" in answer.QUOTA_SPENT and "Open in Claude" in answer.QUOTA_SPENT and len(answer.QUOTA_SPENT) <= 300
    assert issubclass(LLMQuotaExhausted, LLMError)
