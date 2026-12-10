"""Django settings. Every secret comes from the environment (see .env.example)."""
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    # Off unless a laptop .env turns it on: a server that forgets the variable must not show tracebacks.
    DEBUG=(bool, False),
    LLM_BACKEND=(str, "gemini"),
    GEMINI_API_KEY=(str, ""),
    GEMINI_MODEL=(str, "gemini-3.5-flash"),
    GEMINI_FALLBACK_MODELS=(list, ["gemini-3.5-flash-lite"]),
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

DEBUG = env("DEBUG")
SECRET_KEY = env("SECRET_KEY", default="")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("SECRET_KEY is not set. Set it (fly secrets set SECRET_KEY=...) or DEBUG=true for a laptop.")
    SECRET_KEY = "dev-only-not-secret-change-me"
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
    "ops",
    "research",
    "agent",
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
# Keep each worker's database connection open between requests: opening one (TCP and TLS to Postgres)
# costs more than most pages' queries. Health checks drop a connection the database has closed.
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=600)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Rate limits (sign-up, login, "Ask this paper") count in the cache, so it must be shared by every web
# process: the database cache on the cloud ("dbcache://django_cache", made by `createcachetable`).
CACHES = {"default": env.cache_url("CACHE_URL", default="locmemcache://")}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
WHITENOISE_MIMETYPES = {".mjs": "text/javascript"}  # PDF.js ships ES modules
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
# Fewer sign-ups per address than allauth's default of 20 a minute; the rest keep allauth's defaults.
ACCOUNT_RATE_LIMITS = {"signup": env("SIGNUP_RATE_LIMIT", default="5/h/ip")}
# Behind Fly's proxy every request comes from the proxy; the visitor's address is in this header.
ALLAUTH_TRUSTED_CLIENT_IP_HEADER = env("TRUSTED_CLIENT_IP_HEADER", default="") or None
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
# Static files get content-hashed names (app.3f9a1c.css) and gzip/brotli copies at build time, so browsers
# cache them for a year and never re-download them until they change. The manifest is made by the
# collectstatic in the Dockerfile, which runs with the same setting whether or not a bucket is set.
STATIC_BACKEND = env("STATIC_BACKEND", default="django.contrib.staticfiles.storage.StaticFilesStorage" if DEBUG
                     else "whitenoise.storage.CompressedManifestStaticFilesStorage")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": STATIC_BACKEND},
}
if AWS_STORAGE_BUCKET_NAME:
    STORAGES["default"] = {"BACKEND": "storages.backends.s3.S3Storage"}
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
    # Fly redirects http to https at the edge (force_https); HSTS tells browsers to never try http again.
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 30)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    # Fly's health check calls the machine over plain http, without the forwarded-proto header.
    SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
    SECURE_REFERRER_POLICY = "same-origin"

# Deliberate, so `check --deploy` passes in CI:
# W019: the paper page shows its PDF in a same-origin frame, so X_FRAME_OPTIONS is SAMEORIGIN, not DENY.
# W005, W021: the site lives on a *.fly.dev name we do not own, so HSTS must not claim fly.dev's other
# subdomains or ask for the browsers' preload list. Revisit both with a custom domain.
SILENCED_SYSTEM_CHECKS = ["security.W019", "security.W005", "security.W021"]

# Weekly JSON copies of the database kept in the bucket (ops/backup.py); about two months.
BACKUP_KEEP = env.int("BACKUP_KEEP", default=8)

# "Ask this paper" answers per reader per day; each answer is one paid model call.
ASK_DAILY_LIMIT = env.int("ASK_DAILY_LIMIT", default=30)
# Trending papers on Explore whose summary card is built each day (one model call each)
EXPLORE_CARDS_PER_DAY = env.int("EXPLORE_CARDS_PER_DAY", default=5)

# Error reports. Empty = off (laptops and tests). The free Sentry plan is enough for a class project.
SENTRY_DSN = env("SENTRY_DSN", default="")
if SENTRY_DSN:
    import sentry_sdk

    def _drop_headers(event, hint):
        # The paper chat sends the reader's own Anthropic key in a header: no request headers leave the site.
        req = event.get("request") or {}
        req.pop("headers", None)
        if "/mcp/k/" in (req.get("url") or ""):  # the key is in the URL for Claude apps' connectors
            req["url"] = req["url"].split("/mcp/k/")[0] + "/mcp/k/[key]"
        return event

    sentry_sdk.init(dsn=SENTRY_DSN, before_send=_drop_headers, environment=env("SENTRY_ENVIRONMENT", default="production"),
                    traces_sample_rate=env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.0),
                    # No emails, cookies or request bodies leave the site.
                    data_collection={"user_info": False, "cookies": {"mode": "off"}, "http_bodies": [],
                                     "gen_ai": {"inputs": False, "outputs": False}})

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {"django": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}

# LLM service (llm/factory.py picks the backend at call time)
LLM_BACKEND = env("LLM_BACKEND")
GEMINI_API_KEY = env("GEMINI_API_KEY")
GEMINI_MODEL = env("GEMINI_MODEL")
GEMINI_FALLBACK_MODELS = env("GEMINI_FALLBACK_MODELS")  # tried in order when the main model's daily quota runs out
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

from .q import Q_CLUSTER  # noqa: E402, F401
