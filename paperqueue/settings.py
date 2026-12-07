"""Django settings. Every secret comes from the environment (see .env.example)."""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, True),
    LLM_BACKEND=(str, "gemini"),
    GEMINI_API_KEY=(str, ""),
    GEMINI_MODEL=(str, "gemini-3.5-flash"),
    OLLAMA_URL=(str, "http://localhost:11434"),
    OLLAMA_MODEL=(str, "qwen2.5:7b"),
    FEED_BACKEND=(str, "seed"),
    X_BEARER_TOKEN=(str, ""),
    OPENALEX_API_KEY=(str, ""),
    SEMANTIC_SCHOLAR_API_KEY=(str, ""),
    VOICE_BACKEND=(str, "kokoro"),
    VIDEO_BACKEND=(str, "pipeline"),
    KOKORO_VOICE=(str, "af_heart"),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY", default="dev-only-not-secret-change-me")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1", ".trycloudflare.com"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=["https://*.trycloudflare.com"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_q",
    "accounts",
    "llm",
    "papers",
    "reading",
    "cards",
    "videos",
    "feed",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "paperqueue.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "paperqueue.wsgi.application"

DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# The paper page shows our own PDF copy in a frame beside the overview.
X_FRAME_OPTIONS = "SAMEORIGIN"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "home"

# LLM service (llm/factory.py picks the backend at call time)
LLM_BACKEND = env("LLM_BACKEND")
GEMINI_API_KEY = env("GEMINI_API_KEY")
GEMINI_MODEL = env("GEMINI_MODEL")
OLLAMA_URL = env("OLLAMA_URL")
OLLAMA_MODEL = env("OLLAMA_MODEL")

# Video narration: "kokoro" (local model) or "silent" (timed silence, for tests)
VOICE_BACKEND = env("VOICE_BACKEND")
# "pipeline": the worker renders videos itself (Manim). "skill": each reader connects their own Claude: a video
# agent on their computer (Claude Code with the explainer-video skill, tools/video_agent.py) takes the jobs that
# reader asked for through /videos/agent/ and uploads the result.
VIDEO_BACKEND = env("VIDEO_BACKEND")
# A skill run takes much longer than the built-in pipeline; give it longer before a job counts as stuck.
VIDEO_STALE_MINUTES = 120 if VIDEO_BACKEND == "skill" else 30
KOKORO_VOICE = env("KOKORO_VOICE")

# Feed: "seed" uses feed/fixtures/seed_posts.json, "x" calls the paid X API
FEED_BACKEND = env("FEED_BACKEND")
X_BEARER_TOKEN = env("X_BEARER_TOKEN")
# Optional: OpenAlex works without a key, but a free key raises the daily budget 10x.
OPENALEX_API_KEY = env("OPENALEX_API_KEY")
# Optional: without a key Semantic Scholar shares one rate limit with everyone and often answers 429.
SEMANTIC_SCHOLAR_API_KEY = env("SEMANTIC_SCHOLAR_API_KEY")

from .q import Q_CLUSTER  # noqa: E402,F401
