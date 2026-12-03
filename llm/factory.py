from django.conf import settings

from .base import LLMError, LLMService


def get_llm() -> LLMService:
    """Pick the model backend from settings.LLM_BACKEND, read at call time."""
    backend = settings.LLM_BACKEND
    if backend == "fake":
        from .fake import FakeLLM

        return FakeLLM.current()
    if backend == "gemini":
        from .gemini import GeminiService

        return GeminiService()
    if backend == "ollama":
        from .ollama import OllamaService

        return OllamaService()
    raise LLMError(f"Unknown LLM_BACKEND {backend!r}; use gemini, ollama or fake")
