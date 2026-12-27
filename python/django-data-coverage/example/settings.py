from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, MIDDLEWARE, databases

# dict.fromkeys drops duplicates: the shared settings may already have django-boosted.
INSTALLED_APPS = list(
    dict.fromkeys(["django_boosted", *INSTALLED_APPS, "django_data_coverage", "samples"])
)
MIDDLEWARE = list(dict.fromkeys([*MIDDLEWARE, "django_boosted.middleware.CurrentUserMiddleware"]))
DATABASES = databases("data_coverage")
