from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class RustBridgeConfig(AppConfig):
    name = "django_rust_bridge"
    verbose_name = _("Rust API")
    default_auto_field = "django.db.models.BigAutoField"
