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
