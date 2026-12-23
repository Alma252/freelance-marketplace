"""
Django settings for Marketplace Freelance.

Secrets (secret key, database password) are read from environment variables,
loaded from a local `.env` file that is NOT committed to Git (see .env.example).
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# --- Security ----------------------------------------------------------------
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is not set. Copy .env.example to .env and fill it in."
    )

DEBUG = os.getenv("DJANGO_DEBUG", "0") == "1"


def env_list(name):
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


# localhost is always allowed: the health check inside the container uses it
ALLOWED_HOSTS = ["localhost", "127.0.0.1", *env_list("ALLOWED_HOSTS")]
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")  # e.g. https://market.example.com

# Set to 1 ONLY behind a reverse proxy that terminates HTTPS and sets the headers
# X-Forwarded-Proto and X-Forwarded-For itself; otherwise visitors could forge them.
BEHIND_HTTPS_PROXY = os.getenv("BEHIND_HTTPS_PROXY", "0") == "1"
if BEHIND_HTTPS_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^health/$", r"^metrics$"]  # asked inside the network
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30

# --- Applications ------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",

    "accounts",
    "projects",
    "proposals",
    "profiles",
    "workspace",
    "reviews",
    "notifications",
    "reports",
    "panel",
    "assistant",
    "wallet",
    "disputes",
    "interviews",
]

MIDDLEWARE = [
    "FreelanceMarketplace.metrics.MetricsMiddleware",  # first: times the whole request
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # static files without a second server
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "FreelanceMarketplace.urls"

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
                "accounts.context_processors.role",
                "workspace.context_processors.unread_messages",
                "notifications.context_processors.unread_notifications",
            ],
        },
    },
]

WSGI_APPLICATION = "FreelanceMarketplace.wsgi.application"

# --- Database (the PostgreSQL database designed in assignment 2) --------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "lab_freelance"),
        "USER": os.getenv("DB_USER", ""),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

# In production several processes run side by side. The rate limiter counts in the
# cache, so the cache must be shared: a table (made by `setup_database`).
if not DEBUG:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "django_cache",
        }
    }

# the tables are created by the SQL scripts in database/, also for the test database
TEST_RUNNER = "FreelanceMarketplace.test_runner.SQLSchemaRunner"

# --- Authentication ------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:home"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

PASSWORD_RESET_TIMEOUT = 60 * 30

# --- E-mail (printed in the terminal unless EMAIL_HOST is set) -------------------
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)
EMAIL_PORT = int(os.getenv("EMAIL_PORT") or 587)
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "1") == "1"
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = (
    os.getenv("DEFAULT_FROM_EMAIL") or "Marketplace Freelance <no-reply@marketplace.local>"
)
# used for the links inside e-mails that are sent outside of a request
SITE_URL = (os.getenv("SITE_URL") or "http://127.0.0.1:8000").rstrip("/")

# --- AI assistant (any OpenAI-compatible API; empty AI_BASE_URL switches it off) ------
AI_BASE_URL = os.getenv("AI_BASE_URL", "").rstrip("/")
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "")
AI_EMBED_MODEL = os.getenv("AI_EMBED_MODEL", "")  # empty: no semantic search
AI_TIMEOUT = int(os.getenv("AI_TIMEOUT") or 180)  # a local model on a CPU is slow
AI_MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS") or 1500)
AI_REASONING_EFFORT = os.getenv("AI_REASONING_EFFORT", "")
# Gemma on Cloudflare "thinks" first and uses up AI_MAX_TOKENS before it answers
AI_DISABLE_THINKING = os.getenv("AI_DISABLE_THINKING", "0") == "1"

# --- Internationalization -------------------------------------------------------
LANGUAGE_CODE = "fa"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

# --- Static files -----------------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # filled by `collectstatic`
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        # production: a hash in every file name, so browsers never use an old version
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

# --- Private uploads (delivery files) -- never served directly, only through a view
PRIVATE_MEDIA_ROOT = Path(os.getenv("PRIVATE_MEDIA_ROOT") or BASE_DIR / "private_media")
MAX_DELIVERY_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

# --- Monitoring: Prometheus reads /metrics with this token; empty: no /metrics -------
METRICS_TOKEN = os.getenv("METRICS_TOKEN", "")

# --- Logging: everything to the terminal; Docker collects it (`docker compose logs`) --
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "line": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "line"}},
    "root": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL") or "INFO"},
    # errors of requests arrive here with their traceback; no second handler of its own
    "loggers": {"django": {"handlers": [], "level": "INFO", "propagate": True}},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
