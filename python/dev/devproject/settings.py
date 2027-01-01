"""Base settings: each package's example/settings.py adds its apps and database name."""

import os
from pathlib import Path

SECRET_KEY = "development-only"
DEBUG = True

INSTALLED_APPS = [
    "django_boosted",  # before the admin, whose templates it extends
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_boosted.middleware.CurrentUserMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [Path(__file__).parent / "templates"],  # the choice of the language
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]
ROOT_URLCONF = "devproject.urls"
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True

# The texts of the code are in English, which is also what a visitor sees if their browser asks for
# a language that is not here. Each package has its translations in its "locale" folder.
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("fr", "French")]
LANGUAGE_COOKIE_AGE = 365 * 24 * 3600  # the choice made in the admin

# SQLite, unlike the others, warns that it does not store the comments on columns.
SILENCED_SYSTEM_CHECKS = ["fields.W163"]


def databases(name):
    """The database chosen by DATABASE: sqlite (the default), postgres or mysql."""
    choice = os.environ.get("DATABASE", "sqlite")
    if choice == "postgres":
        return postgres(name)
    if choice == "mysql":
        return mysql(name)
    if choice != "sqlite":
        raise ValueError(f"DATABASE must be sqlite, postgres or mysql, not {choice!r}.")
    path = Path(__file__).parents[1] / f"{name}.sqlite3"
    return {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": path}}


def mysql(name):
    """MySQL or MariaDB. The defaults match python/compose.yaml."""
    return {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("MYSQL_DATABASE", name),
            "USER": os.environ.get("MYSQL_USER", "root"),
            "PASSWORD": os.environ.get("MYSQL_PASSWORD", "mysql"),
            "HOST": os.environ.get("MYSQL_HOST", "127.0.0.1"),
            "PORT": os.environ.get("MYSQL_PORT", "3306"),
        }
    }


def postgres(name, engine="django.db.backends.postgresql"):
    """The defaults match python/compose.yaml; the usual PG* variables override them."""
    return {
        "default": {
            "ENGINE": engine,
            "NAME": os.environ.get("PGDATABASE", name),
            "USER": os.environ.get("PGUSER", "postgres"),
            "PASSWORD": os.environ.get("PGPASSWORD", "postgres"),
            "HOST": os.environ.get("PGHOST", "localhost"),
            "PORT": os.environ.get("PGPORT", "5432"),
        }
    }
