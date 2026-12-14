import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent
PORT = os.environ.get("PORT", "8000")


def env_flag(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"true", "yes", "on", "1"}


try:
    origin = urlsplit(os.environ.get("APP_ORIGIN", f"http://localhost:{PORT}").strip())
    origin_port = origin.port
except ValueError as exc:
    raise ImproperlyConfigured("APP_ORIGIN must be the full browser origin.") from exc

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
if (
    not origin.hostname
    or origin.username is not None
    or origin.path not in {"", "/"}
    or origin.query
    or origin.fragment
    or (origin.scheme != "https" and (origin.scheme != "http" or origin.hostname not in LOCAL_HOSTS))
):
    raise ImproperlyConfigured("APP_ORIGIN must be an HTTPS origin or an HTTP loopback origin.")

PASSKEY_RP_ID = origin.hostname
PASSKEY_RP_NAME = "BOARDLOG"
APP_HOST = f"[{PASSKEY_RP_ID}]" if ":" in PASSKEY_RP_ID else PASSKEY_RP_ID
HTTPS = origin.scheme == "https"
nondefault_port = origin_port is not None and origin_port != (443 if HTTPS else 80)
APP_ORIGIN = f"{origin.scheme}://{APP_HOST}" + (f":{origin_port}" if nondefault_port else "")
DEBUG = env_flag("DEBUG", default=not HTTPS)
SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY and os.environ.get("SECRET_KEY_FILE"):
    try:
        SECRET_KEY = Path(os.environ["SECRET_KEY_FILE"]).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ImproperlyConfigured("Cannot read SECRET_KEY_FILE.") from exc
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set SECRET_KEY or SECRET_KEY_FILE when DEBUG is disabled.")
    SECRET_KEY = "django-insecure-boardlog-development-only"

ALLOWED_HOSTS = list(dict.fromkeys([APP_HOST, "localhost", "127.0.0.1", "[::1]"]))
ALLOWED_HOSTS += [host.strip() for host in os.environ.get("APP_ALLOWED_HOSTS", "").split(",") if host.strip()]
CSRF_TRUSTED_ORIGINS = [APP_ORIGIN]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "journal",
    "trips",
    "progression",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.RiderOnboardingMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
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

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("DB_PATH", BASE_DIR / "db.sqlite3"),
        "OPTIONS": {"timeout": 20},
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

LANGUAGE_CODE = "ru"
TIME_ZONE = os.environ.get("TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = Path(os.environ.get("STATIC_ROOT", BASE_DIR / "staticfiles"))
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# Browser cookies are shared across ports on the same host.
BOARDLOG_SHARED_HOST = env_flag("BOARDLOG_SHARED_HOST")
if BOARDLOG_SHARED_HOST:
    SESSION_COOKIE_NAME = "boardlog_sessionid"
    CSRF_COOKIE_NAME = "boardlog_csrftoken"
    MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

SESSION_COOKIE_AGE = 30 * 24 * 60 * 60
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SECURE = HTTPS
SECURE_SSL_REDIRECT = HTTPS
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SECURE_HSTS_SECONDS = 31536000 if HTTPS else 0
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if env_flag("TRUST_X_FORWARDED_PROTO"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
