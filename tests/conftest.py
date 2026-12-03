import pytest


@pytest.fixture(autouse=True)
def _offline_settings(settings, tmp_path):
    """Tests never touch the network or real keys."""
    settings.LLM_BACKEND = "fake"
    settings.GEMINI_API_KEY = ""
    settings.FEED_BACKEND = "seed"
    settings.MEDIA_ROOT = tmp_path / "media"
