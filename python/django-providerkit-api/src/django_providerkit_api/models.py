import hashlib
import json

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from providerkit_api import ApiProvider, Description, DescriptionError
from providerkit_api.description import Field, Rule

from .audit import AuditedModel
from .secrets import decrypt, encrypt

#: Entries that say what the source is, beside how to call it.
ABOUT = (
    "display_name", "publisher", "license", "license_url", "citation", "site_url",
    "documentation_url",
)  # fmt: skip
_KEY_NAMES = {
    "authorization", "proxy-authorization", "x-api-key", "api-key", "api_key", "apikey", "key",
    "token", "access_token", "password", "secret", "cookie",
}  # fmt: skip


class ApiSource(AuditedModel):
    """A web API: what it is, how to call it, and where its records are."""

    class Format(models.TextChoices):
        JSON = "json", "JSON"
        CSV = "csv", "CSV"
        XML = "xml", "XML"

    class Authentication(models.TextChoices):
        NONE = "none", "No key"
        QUERY = "query", "Key in a parameter"
        HEADER = "header", "Key in a header"
        BEARER = "bearer", "Bearer token"
        BASIC = "basic", "User name and password"

    class Pagination(models.TextChoices):
        NONE = "none", "One answer"
        PAGE = "page", "Page number"
        OFFSET = "offset", "Offset"
        CURSOR = "cursor", "Cursor given by the answer"
        NEXT = "next", "Address given by the answer"

    code = models.CharField(
        max_length=80,
        unique=True,
        validators=[RegexValidator(r"^[a-z0-9]+(-[a-z0-9]+)*\Z", "Use a form like my-source.")],
        help_text="Stable identifier, such as world-bank-population.",
    )
    display_name = models.CharField("name", max_length=200)
    publisher = models.CharField(max_length=200)
    license = models.CharField(max_length=200, help_text="Conditions for using the data.")
    license_url = models.URLField(max_length=500, blank=True)
    citation = models.CharField(max_length=300, help_text="Credit to show with the data.")
    site_url = models.URLField(
        "page for readers", max_length=500, blank=True, help_text="Where to find the data again."
    )
    documentation_url = models.URLField(max_length=500, blank=True)

    url = models.URLField(
        "address", max_length=500, help_text="Without the parameters listed below."
    )
    format = models.CharField(max_length=10, choices=Format, default=Format.JSON)
    delimiter = models.CharField(max_length=1, default=",", help_text="For CSV.")
    encoding = models.CharField(max_length=40, default="utf-8-sig", help_text="For CSV.")
    records = models.CharField(
        "path of the records",
        max_length=200,
        blank=True,
        help_text="Such as data.items. Empty if the answer is the list itself. Try the source to "
        "see what the answer holds.",
    )
    pause = models.FloatField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(60)],
        help_text="Seconds to wait between two requests.",
    )

    auth_kind = models.CharField(
        "how to send the key", max_length=10, choices=Authentication, default=Authentication.NONE
    )
    auth_name = models.CharField("name of the parameter or header", max_length=100, blank=True)
    encrypted_secret = models.TextField(blank=True, editable=False)

    pagination_kind = models.CharField(
        "pages", max_length=10, choices=Pagination, default=Pagination.NONE
    )
    pagination_param = models.CharField(
        "parameter", max_length=100, blank=True, help_text="Holds the page, offset or cursor."
    )
    pagination_start = models.PositiveIntegerField("first page or offset", default=1)
    pagination_size_param = models.CharField("parameter of the size", max_length=100, blank=True)
    pagination_size = models.PositiveIntegerField("records per page", default=0)
    pagination_path = models.CharField(
        "path of what follows",
        max_length=200,
        blank=True,
        help_text="Where the answer gives the next cursor or address.",
    )
    pagination_total = models.CharField(
        "path of the total",
        max_length=200,
        blank=True,
        help_text="Where the answer gives the number of pages, or of records with an offset. "
        "Without it, pages are asked for until one is empty.",
    )

    class Meta:
        verbose_name = "API"
        verbose_name_plural = "APIs"
        ordering = ["code"]

    def __str__(self):
        return self.display_name

    def clean(self):
        super().clean()
        try:
            Description.load(self._own_config())
        except DescriptionError as error:
            field = error.where.replace(".", "_")
            known = {item.name for item in self._meta.fields}
            raise ValidationError({field if field in known else "__all__": str(error)}) from None

    def _own_config(self):
        return {
            "url": self.url,
            "format": self.format,
            "delimiter": self.delimiter,
            "encoding": self.encoding,
            "records": self.records,
            "pause": self.pause,
            "auth": {"kind": self.auth_kind, "name": self.auth_name},
            "pagination": {
                name: getattr(self, f"pagination_{name}")
                for name in ("kind", "param", "start", "size_param", "size", "path", "total")
            },
        }

    def get_config(self):
        """The description of ``python-providerkit-api``. It never holds the key."""
        given = list(self.parameters.all())
        return self._own_config() | {
            "params": {item.name: item.value for item in given if item.kind == "param"},
            "headers": {item.name: item.value for item in given if item.kind == "header"},
            "fields": {item.name: item.get_config() for item in self.fields.all()},
            "rules": [item.get_config() for item in self.rules.all()],
        }

    def get_digest(self):
        """Changes with anything that can change the records."""
        text = json.dumps(self.get_config(), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()

    @property
    def has_secret(self):
        return bool(self.encrypted_secret)

    def set_secret(self, secret):
        """Keep the key for the site of ``url``. An empty text forgets it."""
        self.encrypted_secret = encrypt(secret, self.url) if secret else ""

    def get_provider(self):
        """The provider to call. Raises ``SecretError`` if the key has to be typed again."""
        secret = ""  # nosec B105
        if self.auth_kind != self.Authentication.NONE and self.encrypted_secret:
            secret = decrypt(self.encrypted_secret, self.url)
        return ApiProvider(
            name=self.code,
            config=self.get_config(),
            secret=secret,
            trusted_hosts=frozenset(getattr(settings, "PROVIDERKIT_API_TRUSTED_HOSTS", ())),
            **{name: getattr(self, name) for name in ABOUT},
        )

    def export(self):
        """Everything but the key, for ``load``."""
        about = {name: getattr(self, name) for name in ABOUT}
        return {"name": self.code, **about, "config": self.get_config()}

    @classmethod
    def load(cls, data):
        """Create the source that ``data`` describes, or replace the one with its name.

        Its key is kept. Raises ``ValidationError``.
        """
        if not isinstance(data, dict):
            raise ValidationError("The description must be an object.")
        if unknown := sorted(set(data) - {"name", "config", *ABOUT}):
            raise ValidationError(f"Unknown entries: {', '.join(unknown)}.")
        try:
            api = Description.load(data.get("config") or {})
        except DescriptionError as error:
            raise ValidationError(str(error)) from None
        source = cls.objects.filter(code=data.get("name")).first() or cls(code=data.get("name"))
        for name in ABOUT:
            setattr(source, name, data.get(name, ""))
        for name in ("url", "format", "delimiter", "encoding", "records", "pause"):
            setattr(source, name, getattr(api, name))
        source.auth_kind, source.auth_name = api.auth.kind, api.auth.name
        for name, value in vars(api.pagination).items():
            setattr(source, f"pagination_{name}", value)
        parts = [
            *(ApiParameter(kind="param", name=k, value=v) for k, v in api.params.items()),
            *(ApiParameter(kind="header", name=k, value=v) for k, v in api.headers.items()),
            *(ApiField.build(name, field) for name, field in api.fields.items()),
            *(ApiRule(**vars(rule)) for rule in api.rules),
        ]
        with transaction.atomic():
            source.full_clean()
            source.save()
            for related in (source.parameters, source.fields, source.rules):
                related.all().delete()
            for part in parts:
                part.source = source
                part.full_clean()
                part.save()
        return cls.objects.get(pk=source.pk)


class ApiParameter(AuditedModel):
    class Kind(models.TextChoices):
        PARAM = "param", "Parameter"
        HEADER = "header", "Header"

    source = models.ForeignKey(ApiSource, on_delete=models.CASCADE, related_name="parameters")
    kind = models.CharField(max_length=10, choices=Kind, default=Kind.PARAM)
    name = models.CharField(max_length=100)
    value = models.CharField(max_length=2000, blank=True)

    class Meta:
        verbose_name = "parameter"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "kind", "name"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.name.lower() in _KEY_NAMES:
            raise ValidationError(
                {"name": "This looks like a key. Type it in the section of the key, where it is "
                "encrypted."}
            )  # fmt: skip
        if self.kind == self.Kind.HEADER:
            try:
                Description.load({"url": "https://example.org", "headers": {self.name: self.value}})
            except DescriptionError as error:
                raise ValidationError(error.message) from None


def _parse_choices(text):
    choices = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        name, equals, value = line.partition("=")
        if not equals or not name.strip() or not value.strip():
            raise ValidationError({"choices": f"'{line.strip()}' must look like A = reported."})
        choices[name.strip()] = value.strip()
    return choices


class ApiField(AuditedModel):
    """One value to read from each record."""

    class Type(models.TextChoices):
        TEXT = "text", "Text"
        INTEGER = "integer", "Whole number"
        DECIMAL = "decimal", "Number"
        DATE = "date", "Date"

    class DecimalMark(models.TextChoices):
        POINT = ".", "1,234.5"
        COMMA = ",", "1.234,5"

    source = models.ForeignKey(ApiSource, on_delete=models.CASCADE, related_name="fields")
    name = models.CharField(max_length=100)
    path = models.CharField(
        max_length=200,
        blank=True,
        help_text="Such as country.id. ../ goes to the object around, / to the whole answer.",
    )
    constant = models.CharField(
        max_length=500, blank=True, help_text="Instead of a path: the same text for every record."
    )
    type = models.CharField(max_length=10, choices=Type, default=Type.TEXT)
    choices = models.TextField(
        blank=True, help_text="One replacement per line, such as A = reported."
    )
    date_format = models.CharField(
        max_length=40, blank=True, help_text="Such as %d/%m/%Y. Empty for 2026-12-31."
    )
    decimal_mark = models.CharField(
        "form of numbers", max_length=1, choices=DecimalMark, default=DecimalMark.POINT
    )
    multiplier = models.CharField(
        max_length=20, default="1", help_text="1000 for figures given in thousands."
    )
    decimals = models.PositiveSmallIntegerField(
        "round to", null=True, blank=True, help_text="Number of decimals. Empty to keep them all."
    )
    required = models.BooleanField(
        default=True, help_text="A record without this value is set aside."
    )

    class Meta:
        verbose_name = "field"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "name"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        _parse_choices(self.choices)
        try:
            Field.load(self.get_config(), self.name or "field")
        except DescriptionError as error:
            raise ValidationError(str(error)) from None

    def get_config(self):
        names = (
            "path",
            "constant",
            "type",
            "date_format",
            "decimal_mark",
            "multiplier",
            "decimals",
        )
        return {name: getattr(self, name) for name in names} | {
            "choices": _parse_choices(self.choices),
            "required": self.required,
        }

    @classmethod
    def build(cls, name, field):
        values = dict(vars(field))
        values["choices"] = "\n".join(f"{k} = {v}" for k, v in field.choices.items())
        return cls(name=name, **values)


class ApiRule(AuditedModel):
    """A condition for using a record."""

    class Test(models.TextChoices):
        FILLED = "filled", "has a value"
        EMPTY = "empty", "is empty"
        EQUALS = "equals", "is"
        DIFFERS = "differs", "is not"
        ONE_OF = "one_of", "is one of (a|b|c)"

    class Otherwise(models.TextChoices):
        SKIP = "skip", "Skip the record"
        REJECT = "reject", "Report a problem"

    source = models.ForeignKey(ApiSource, on_delete=models.CASCADE, related_name="rules")
    path = models.CharField(max_length=200)
    test = models.CharField(max_length=10, choices=Test, default=Test.FILLED)
    value = models.CharField(max_length=1000, blank=True)
    otherwise = models.CharField(max_length=10, choices=Otherwise, default=Otherwise.SKIP)

    class Meta:
        verbose_name = "rule"
        ordering = ["id"]

    def __str__(self):
        return f"{self.path} {self.get_test_display()} {self.value}".strip()

    def clean(self):
        super().clean()
        try:
            Rule.load(self.get_config(), "rule")
        except DescriptionError as error:
            raise ValidationError(error.message) from None

    def get_config(self):
        return {name: getattr(self, name) for name in ("path", "test", "value", "otherwise")}
