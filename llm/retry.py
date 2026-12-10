import time
from collections.abc import Callable

import jsonschema

from .base import LLMError, LLMQuotaExhausted, LLMRateLimited


def with_retry(fn: Callable[[], dict], *, schema: dict | None = None, attempts: int = 3, base_delay: float = 2.0) -> dict:
    """Call fn, retrying on rate limits and on answers that break the schema."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            result = fn()
            if schema is not None:
                jsonschema.validate(result, schema)
            return result
        except LLMQuotaExhausted:
            raise  # the day's quota: another try now would fail the same way
        except LLMRateLimited as exc:
            last = exc
        except jsonschema.ValidationError as exc:
            last = exc
        except LLMError as exc:
            last = exc
        if attempt < attempts - 1:
            time.sleep(base_delay * (2**attempt))
    raise LLMError(f"The AI model failed after {attempts} attempts: {last}")
