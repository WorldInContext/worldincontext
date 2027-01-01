from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Session(models.Model):
    """A client signed in to the Rust API, which alone writes this table.

    Delete a session to sign the client out at once. Deactivating the account or changing its
    password does it too.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("user"), on_delete=models.CASCADE, related_name="+"
    )
    # Tokens are random: their SHA-256 is enough to recognise them, and cannot be used instead.
    access_hash = models.CharField(
        max_length=64,
        unique=True,
        db_comment="SHA-256 of the current access token.",
    )
    access_expires_at = models.DateTimeField()
    family_hash = models.CharField(
        max_length=64,
        unique=True,
        db_comment="SHA-256 of the part shared by all the refresh tokens of this session.",
    )
    refresh_hash = models.CharField(
        max_length=64,
        db_comment="SHA-256 of the part that changes at each refresh.",
    )
    password_fingerprint = models.CharField(
        max_length=64,
        db_comment="SHA-256 of the stored password at sign-in: the session ends if it changes.",
    )
    created_at = models.DateTimeField(_("created at"))
    refreshed_at = models.DateTimeField(_("refreshed at"))
    expires_at = models.DateTimeField(
        _("expires at"),
        db_index=True,
        db_comment="Pushed back at each refresh. Expired rows are deleted at sign-in.",
    )

    class Meta:
        verbose_name = _("session")
        verbose_name_plural = _("sessions")
        ordering = ["-refreshed_at"]

    def __str__(self):
        return f"{self.user} ({self.created_at:%Y-%m-%d %H:%M})"


class EmailLink(models.Model):
    """A link sent by e-mail, which proves that its reader owns the address.

    Django creates it and only the Rust API uses it, once. The link itself is not kept.
    """

    class Kind(models.TextChoices):
        SIGN_IN = "sign_in", _("Sign In")
        RESET_PASSWORD = "reset_password", _("Reset Password")  # nosec B105
        VERIFY_EMAIL = "verify_email", _("Verify Email")

    kind = models.CharField(_("kind"), max_length=20, choices=Kind)
    email = models.EmailField(_("email"), db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        on_delete=models.CASCADE,
        related_name="+",
        null=True,
        db_comment="Who wants to add this address. Empty for the other kinds.",
    )
    token_hash = models.CharField(max_length=64, unique=True, db_comment="SHA-256 of the token.")
    created_at = models.DateTimeField(_("created at"))
    expires_at = models.DateTimeField(
        _("expires at"),
        db_index=True,
        db_comment="Expired rows are deleted when another link is sent.",
    )
    used_at = models.DateTimeField(_("used at"), null=True)

    class Meta:
        verbose_name = _("email link")
        verbose_name_plural = _("email links")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} ({self.kind})"


class SignInChallenge(models.Model):
    """A sign-in that waits for the code of a second factor. Only the Rust API writes this table.

    It also counts the wrong codes of the account, for as long as its rows are kept.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    token_hash = models.CharField(max_length=64, unique=True, db_comment="SHA-256 of the token.")
    password_fingerprint = models.CharField(
        max_length=64,
        db_comment="SHA-256 of the stored password: the challenge ends if it changes.",
    )
    failures = models.IntegerField(default=0, db_comment="How many wrong codes were tried.")
    created_at = models.DateTimeField(
        db_index=True, db_comment="Old rows are deleted when another challenge starts."
    )
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} ({self.created_at:%Y-%m-%d %H:%M})"


class Preferences(models.Model):
    """What a user chose in the application. Only the Rust API writes this table.

    An account without a row has the default values, which the application knows.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        on_delete=models.CASCADE,
        related_name="preferences",
    )
    appearance = models.JSONField(
        _("appearance"), db_comment="Theme, light or dark, colours and shapes."
    )
    updated_at = models.DateTimeField(_("updated at"))

    class Meta:
        verbose_name = _("preferences")
        verbose_name_plural = _("preferences")

    def __str__(self):
        return str(self.user)
