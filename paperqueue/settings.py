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
    FIRECRAWL_API_KEY=(str, ""),
    FIRECRAWL_ENABLED=(bool, True),
    OPENALEX_API_KEY=(str, ""),
    SEMANTIC_SCHOLAR_API_KEY=(str, ""),
    VOICE_BACKEND=(str, "kokoro"),
    VIDEO_BACKEND=(str, "pipeline"),
    KOKORO_VOICE=(str, "af_heart"),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY", default="dev-only-not-secret-change-me")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1", ".trycloudflare.com", ".fly.dev"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=["https://*.trycloudflare.com", "https://*.fly.dev"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_q",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.github",
    "accounts",
    "teams",
    "ideas",
    "experiments",
    "daily",
    "weekly",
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
    "allauth.account.middleware.AccountMiddleware",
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
                "teams.context.current_team",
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

LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "home"

# Real accounts (django-allauth): email and password with a verified email, or Google / GitHub.
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_UNIQUE_EMAIL = True
# mandatory on the cloud; "optional" or "none" only for local development without an email server
ACCOUNT_EMAIL_VERIFICATION = env("ACCOUNT_EMAIL_VERIFICATION", default="mandatory")
ACCOUNT_CONFIRM_EMAIL_ON_GET = True
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
ACCOUNT_LOGOUT_ON_GET = False
ACCOUNT_DEFAULT_HTTP_PROTOCOL = env("ACCOUNT_DEFAULT_HTTP_PROTOCOL", default="https" if not DEBUG else "http")
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
SOCIALACCOUNT_LOGIN_ON_GET = False
SOCIALACCOUNT_PROVIDERS = {}
for _name, _scope in (("google", ["profile", "email"]), ("github", ["user:email"])):
    _id = env(f"{_name.upper()}_CLIENT_ID", default="")
    if _id:
        SOCIALACCOUNT_PROVIDERS[_name] = {
            "APPS": [{"client_id": _id, "secret": env(f"{_name.upper()}_CLIENT_SECRET", default=""), "key": ""}],
            "SCOPE": _scope,
        }
# Email: "consolemail://" prints messages to the log (development); on the cloud an SMTP URL such as
# "smtp+tls://user:password@smtp.example.com:587".
EMAIL_CONFIG = env.email_url("EMAIL_URL", default="consolemail://")
vars().update(EMAIL_CONFIG)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Weekly Research Discussion <noreply@localhost>")
SITE_NAME = "Weekly Research Discussion"
# The demo account (seed_demo) is for a laptop showcase only; the cloud site has real sign-ups only.
DEMO_ACCOUNT = env.bool("DEMO_ACCOUNT", default=DEBUG)

# Files (PDFs, thumbnails, videos, slides, experiment figures). Local disk by default; on the cloud an
# S3-compatible bucket (Fly.io's Tigris) when AWS_STORAGE_BUCKET_NAME is set.
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="") or env("BUCKET_NAME", default="")
if AWS_STORAGE_BUCKET_NAME:
    STORAGES = {
        "default": {"BACKEND": "storages.backends.s3.S3Storage"},
        # Not the Manifest variant: the Docker build runs collectstatic without the bucket secrets, so no
        # manifest would exist and every page would fail with a missing-manifest error.
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
    }
    AWS_S3_ENDPOINT_URL = env("AWS_ENDPOINT_URL_S3", default="https://fly.storage.tigris.dev")
    AWS_S3_REGION_NAME = env("AWS_REGION", default="auto")
    AWS_DEFAULT_ACL = None
    AWS_QUERYSTRING_AUTH = True
    AWS_QUERYSTRING_EXPIRE = 6 * 3600
    AWS_S3_FILE_OVERWRITE = False

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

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
# Daily papers: trending lists are scraped with Firecrawl (works without a key at a low rate limit).
FIRECRAWL_API_KEY = env("FIRECRAWL_API_KEY")
FIRECRAWL_ENABLED = env("FIRECRAWL_ENABLED")
# Optional: OpenAlex works without a key, but a free key raises the daily budget 10x.
OPENALEX_API_KEY = env("OPENALEX_API_KEY")
# Optional: without a key Semantic Scholar shares one rate limit with everyone and often answers 429.
SEMANTIC_SCHOLAR_API_KEY = env("SEMANTIC_SCHOLAR_API_KEY")

from .q import Q_CLUSTER  # noqa: F401
