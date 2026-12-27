from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, databases

INSTALLED_APPS = [*INSTALLED_APPS, "django_rust_bridge", "stock"]
DATABASES = databases("rust_bridge")
