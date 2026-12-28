from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, databases

INSTALLED_APPS = [*INSTALLED_APPS, "django_temporal_core", "django_organizations", "register"]
DATABASES = databases("organizations")
