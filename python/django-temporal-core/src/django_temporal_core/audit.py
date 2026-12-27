"""Who recorded a row, built on ``AuditMixin`` from django-boosted."""

from django.conf import settings
from django_boosted.models import AuditMixin, AuditUserField

#: Only the primary key by default: a name or an email would stay in the history for good.
_FORMAT = getattr(settings, "DJANGO_BOOSTED_AUDIT_USER_FORMAT_FIELDS", ("pk",))
_SEPARATOR = getattr(settings, "DJANGO_BOOSTED_AUDIT_USER_SEPARATOR", "_")

AUDIT_FIELDS = ("created_by", "created_at", "updated_by", "updated_at")


class AuditField(AuditUserField):
    """An ``AuditUserField`` fit for packages that ship their migrations."""

    def deconstruct(self):
        # The options come from the project's settings. In a migration, they would make
        # makemigrations ask for changes inside the installed package.
        name, _, args, kwargs = super().deconstruct()
        for option in ("format_fields", "separator", "mode", "default"):
            kwargs.pop(option, None)
        return name, "django.db.models.CharField", args, kwargs

    def pre_save(self, model_instance, add):
        if self.mode == "updated":
            # Without a current user, do not credit the previous one with this write.
            setattr(model_instance, self.attname, self.get_default())
        value = super().pre_save(model_instance, add)
        setattr(model_instance, self.attname, value)
        return value


class AuditedModel(AuditMixin):
    """``AuditMixin`` for the models of reusable packages."""

    created_by = AuditField(format_fields=_FORMAT, separator=_SEPARATOR, mode="created")
    updated_by = AuditField(format_fields=_FORMAT, separator=_SEPARATOR, mode="updated")

    class Meta:
        abstract = True
