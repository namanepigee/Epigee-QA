"""Django settings. Values come from shared/config.py (backend/.env); nothing is hard-coded per machine."""
from __future__ import annotations

from urllib.parse import parse_qs, unquote, urlparse

from shared.config import BACKEND_DIR, env

BASE_DIR = BACKEND_DIR
DEBUG = env.NODE_ENV != "production"
SECRET_KEY = env.APP_SECRET
ALLOWED_HOSTS = ["*"] if DEBUG else ["localhost", "127.0.0.1"]

INSTALLED_APPS = [
    "django.contrib.postgres",
    "corsheaders",
    "rest_framework",
    "shared.db",
    "api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "api.middleware.RequestLogMiddleware",
]

ROOT_URLCONF = "epigee.urls"
WSGI_APPLICATION = "epigee.wsgi.application"
APPEND_SLASH = False


def _database_from_url(url: str) -> dict:
    if not url:
        raise RuntimeError("DATABASE_URL is required (backend/.env). Example: postgresql://user:pass@localhost:5432/epigee_qa_db")
    u = urlparse(url)
    options = {}
    schema = parse_qs(u.query).get("schema", [None])[0]
    if schema and schema != "public":
        options["options"] = f"-c search_path={schema}"
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(u.path.lstrip("/")),
        "USER": unquote(u.username or ""),
        "PASSWORD": unquote(u.password or ""),
        "HOST": u.hostname or "localhost",
        "PORT": str(u.port or 5432),
        "OPTIONS": options,
        "CONN_MAX_AGE": 0,
    }


DATABASES = {"default": _database_from_url(env.DATABASE_URL)}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

USE_TZ = True
TIME_ZONE = "UTC"

# Uploads: per-file size is checked in the documents view (same message as before)
DATA_UPLOAD_MAX_MEMORY_SIZE = env.MAX_UPLOAD_MB * 1024 * 1024 * 2
FILE_UPLOAD_MAX_MEMORY_SIZE = env.MAX_UPLOAD_MB * 1024 * 1024 * 2
DATA_UPLOAD_MAX_NUMBER_FILES = 20

CORS_ALLOW_CREDENTIALS = True
if DEBUG:
    CORS_ALLOW_ALL_ORIGINS = True
else:
    CORS_ALLOWED_ORIGINS = [env.CLIENT_URL]

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "api.errors.exception_handler",
}

LOGGING = {"version": 1, "disable_existing_loggers": False}

from shared.utils.logger import install_django_logging  # noqa: E402

install_django_logging()
