from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, MIDDLEWARE, databases

INSTALLED_APPS = [*INSTALLED_APPS, "django_boosted", "django_data_coverage", "samples"]
MIDDLEWARE = [*MIDDLEWARE, "django_boosted.middleware.CurrentUserMiddleware"]
DATABASES = databases("data_coverage")
