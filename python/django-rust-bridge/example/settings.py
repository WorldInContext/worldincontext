from pathlib import Path

from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, MIDDLEWARE, databases

INSTALLED_APPS = [
    *INSTALLED_APPS,
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.mfa",
    "django_rust_bridge",
    "stock",
]
DATABASES = databases("rust_bridge")
# The migrations of Pymissive do not work on MySQL.
if DATABASES["default"]["ENGINE"] != "django.db.backends.mysql":
    INSTALLED_APPS += ["django_geoaddress", "django_providerkit", "django_pymissive"]
MIDDLEWARE = [*MIDDLEWARE, "allauth.account.middleware.AccountMiddleware"]

RUST_BRIDGE_CATALOGS = [Path(__file__).parent / "catalog" / "catalog.toml"]
RUST_BRIDGE_EMAILS = {
    "SECRET": "development-only-0123456789abcdef",
    "APP_URL": "http://localhost:8090/",
    "APP_NAME": "Stock",
}
PYMISSIVE_FORCE_PROVIDER = "fake"
PYMISSIVE_DEFAULT_SENDER = {"name": "Stock", "email": "stock@example.org"}
PROVIDERKIT_PROVIDERS_CONFIG = {"fake": {"SLEEP_SECONDS": 0, "FAILURE_RATE": 0}}
