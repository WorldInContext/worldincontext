import tempfile

from devproject.settings import *  # noqa: F403
from devproject.settings import INSTALLED_APPS, databases

INSTALLED_APPS = [*INSTALLED_APPS, "django_providerkit", "django_data_bridge", "catalogue"]
DATABASES = databases("data_bridge")
MEDIA_ROOT = tempfile.gettempdir()
DATA_BRIDGE_PIPELINES = ["catalogue.pipelines.Parts", "catalogue.pipelines.PriceList"]
