from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, MIDDLEWARE, databases

INSTALLED_APPS = [
    *INSTALLED_APPS,
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.mfa",
    "django_geoaddress",
    "django_providerkit",
    "django_pymissive",
    "django_rust_bridge",
    "stock",
]
MIDDLEWARE = [*MIDDLEWARE, "allauth.account.middleware.AccountMiddleware"]
DATABASES = databases("rust_bridge")

RUST_BRIDGE_EMAILS = {
    "SECRET": "development-only-0123456789abcdef",
    "APP_URL": "http://localhost:8090/",
    "APP_NAME": "Stock",
}
PYMISSIVE_FORCE_PROVIDER = "fake"
PYMISSIVE_DEFAULT_SENDER = {"name": "Stock", "email": "stock@example.org"}
PROVIDERKIT_PROVIDERS_CONFIG = {"fake": {"SLEEP_SECONDS": 0, "FAILURE_RATE": 0}}
