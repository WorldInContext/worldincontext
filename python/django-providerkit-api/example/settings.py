from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, databases

INSTALLED_APPS = [*INSTALLED_APPS, "django_providerkit_api"]
DATABASES = databases("providerkit_api")
# What this project does with the records: the admin offers these names.
PROVIDERKIT_API_FIELDS = {"place": "Place", "day": "Day", "value": "Value"}
