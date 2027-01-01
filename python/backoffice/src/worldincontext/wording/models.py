from django.conf import settings
from django.db import models
from django.db.models.functions import MD5
from django.utils.translation import gettext_lazy as _
from django_temporal_core.audit import AuditedModel


class Translation(AuditedModel):
    """What the application shows in another language instead of a French text of the database.

    The text is the key, so that two indicators with the same theme share its translation. When the
    French text changes, it is shown in French until someone translates it again.
    """

    language = models.CharField(
        _("language"),
        max_length=10,
        choices=[item for item in settings.LANGUAGES if item[0] != "fr"],
        default="en",
    )
    text = models.TextField(_("French text"), help_text=_("Exactly as it is in the database."))
    translation = models.TextField(_("translation"))
    is_custom = models.BooleanField(
        _("changed here"),
        default=False,
        editable=False,
        db_comment="True when an administrator wrote it: add_translations then leaves it as it is.",
    )

    class Meta:
        verbose_name = _("translation")
        verbose_name_plural = _("translations")
        ordering = ["language", "text"]
        constraints = [
            # Some texts are too long to be indexed themselves.
            models.UniqueConstraint("language", MD5("text"), name="one_translation_by_language"),
        ]

    def __str__(self):
        return self.translation[:100]
