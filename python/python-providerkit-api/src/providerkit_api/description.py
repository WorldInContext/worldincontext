"""How to call an API and read its answer, as plain data that JSON can hold.

Nothing here is ever executed: a path only looks up keys, and every other choice is one of a
closed list.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from decimal import Decimal, InvalidOperation
from typing import Any, Self
from urllib.parse import parse_qsl, urlsplit

FORMATS = ("json", "csv", "xml")
AUTHENTICATIONS = ("none", "query", "header", "bearer", "basic")
PAGINATIONS = ("none", "page", "offset", "cursor", "next")
TYPES = ("text", "integer", "decimal", "date")
TESTS = ("filled", "empty", "equals", "differs", "one_of")
OUTCOMES = ("skip", "reject")
DECIMAL_MARKS = (".", ",")


class DescriptionError(ValueError):
    """The description cannot work. ``where`` names the part to correct."""

    def __init__(self, where: str, message: str):
        self.where = where
        self.message = message
        super().__init__(f"{where}: {message}")


class _Part:
    @classmethod
    def load(cls, data: Any, where: str) -> Self:
        if not isinstance(data, Mapping):
            raise DescriptionError(where, "must be an object.")
        known = {item.name for item in fields(cls)}
        if unknown := sorted(set(map(str, data)) - known):
            raise DescriptionError(where, f"unknown entries: {', '.join(unknown)}.")
        try:
            part = cls(**data)
        except TypeError:
            raise DescriptionError(where, "an entry is missing.") from None
        part.check(where)
        return part

    def check(self, where: str):
        pass


def _one_of(value, allowed, where):
    if value not in allowed:
        raise DescriptionError(where, f"must be one of {', '.join(allowed)}.")


def _texts(value, where):
    if not isinstance(value, Mapping) or not all(
        isinstance(text, str) for pair in value.items() for text in pair
    ):
        raise DescriptionError(where, "must map texts to texts.")


def _text(value, where):
    if not isinstance(value, str):
        raise DescriptionError(where, "must be a text.")


@dataclass(frozen=True, kw_only=True)
class Authentication(_Part):
    """Where the key goes. The key itself is never part of a description."""

    kind: str = "none"
    #: Name of the query parameter or header.
    name: str = ""

    def check(self, where):
        _one_of(self.kind, AUTHENTICATIONS, f"{where}.kind")
        _text(self.name, f"{where}.name")
        if self.kind in ("query", "header") and not self.name:
            raise DescriptionError(f"{where}.name", f"is needed to send the key as a {self.kind}.")


@dataclass(frozen=True, kw_only=True)
class Pagination(_Part):
    """How to get the following answers.

    ``page`` and ``offset`` count, ``cursor`` sends back a text found in the answer, and
    ``next`` follows an address found in it.
    """

    kind: str = "none"
    #: Query parameter that holds the page, the offset or the cursor.
    param: str = ""
    #: Number of the first page, or first offset.
    start: int = 1
    size_param: str = ""
    size: int = 0
    #: Where the answer gives the next cursor or address.
    path: str = ""
    #: Where the answer gives the number of pages, or of records with ``offset``. Without it,
    #: pages are asked for until one is empty.
    total: str = ""

    def check(self, where):
        _one_of(self.kind, PAGINATIONS, f"{where}.kind")
        for name in ("param", "size_param", "path", "total"):
            _text(getattr(self, name), f"{where}.{name}")
        for name in ("start", "size"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise DescriptionError(f"{where}.{name}", "must be a whole number.")
        needed = {
            "page": ("param",),
            "offset": ("param", "size"),
            "cursor": ("param", "path"),
            "next": ("path",),
        }
        for name in needed.get(self.kind, ()):
            if not getattr(self, name):
                raise DescriptionError(f"{where}.{name}", f"is needed by '{self.kind}'.")
        if self.size_param and not self.size:
            raise DescriptionError(f"{where}.size", "is needed with the size parameter.")


@dataclass(frozen=True, kw_only=True)
class Field(_Part):
    """One value to read from each record, or a constant."""

    path: str = ""
    constant: str = ""
    type: str = "text"
    #: What to replace the texts of the source with. Another text is a problem.
    choices: Mapping[str, str] = field(default_factory=dict)
    #: For a date that is not written like 2026-12-31, such as ``%d/%m/%Y``.
    date_format: str = ""
    decimal_mark: str = "."
    #: For figures given in thousands, for instance.
    multiplier: str = "1"
    #: Round to this number of decimals, for averages given as 81.3048780487805.
    decimals: int | None = None
    #: Whether a record without this value is a problem.
    required: bool = True

    def check(self, where):
        for name in ("path", "constant", "date_format", "multiplier"):
            _text(getattr(self, name), f"{where}.{name}")
        if bool(self.path) == bool(self.constant):
            raise DescriptionError(where, "needs either a path or a constant.")
        _one_of(self.type, TYPES, f"{where}.type")
        _one_of(self.decimal_mark, DECIMAL_MARKS, f"{where}.decimal_mark")
        _texts(self.choices, f"{where}.choices")
        if type(self.required) is not bool:
            raise DescriptionError(f"{where}.required", "must be true or false.")
        if self.decimals is not None and (type(self.decimals) is not int or self.decimals < 0):
            raise DescriptionError(f"{where}.decimals", "must be a whole number, or null.")
        try:
            usable = Decimal(self.multiplier).is_finite() and Decimal(self.multiplier) != 0
        except InvalidOperation:
            usable = False
        if not usable:
            raise DescriptionError(f"{where}.multiplier", "must be a number other than 0.")


@dataclass(frozen=True, kw_only=True)
class Rule(_Part):
    """A condition to use a record. Otherwise it is skipped, or reported as a problem."""

    path: str
    test: str
    #: With ``one_of``, the texts are separated by ``|``.
    value: str = ""
    otherwise: str = "skip"

    def check(self, where):
        _text(self.path, f"{where}.path")
        _text(self.value, f"{where}.value")
        if not self.path:
            raise DescriptionError(f"{where}.path", "is needed.")
        _one_of(self.test, TESTS, f"{where}.test")
        _one_of(self.otherwise, OUTCOMES, f"{where}.otherwise")


@dataclass(frozen=True, kw_only=True)
class Description:
    url: str
    params: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    auth: Authentication = field(default_factory=Authentication)
    format: str = "json"
    #: For CSV.
    delimiter: str = ","
    encoding: str = "utf-8-sig"
    #: Where the records are in the answer. Empty if the answer is the list itself.
    records: str = ""
    pagination: Pagination = field(default_factory=Pagination)
    #: Seconds to wait between two requests.
    pause: float = 0
    fields: Mapping[str, Field] = field(default_factory=dict)
    rules: tuple[Rule, ...] = ()

    @classmethod
    def load(cls, data: Mapping[str, Any]) -> Self:
        """Check a description made of dictionaries, lists, texts and numbers."""
        data = dict(data)
        if unknown := sorted(set(data) - {item.name for item in fields(cls)}):
            raise DescriptionError("description", f"unknown entries: {', '.join(unknown)}.")
        columns, rules = data.get("fields") or {}, data.get("rules") or []
        if not isinstance(columns, Mapping):
            raise DescriptionError("fields", "must be an object.")
        if not isinstance(rules, list | tuple):
            raise DescriptionError("rules", "must be a list.")
        description = cls(
            **{
                **data,
                "url": data.get("url", ""),
                "auth": Authentication.load(data.get("auth") or {}, "auth"),
                "pagination": Pagination.load(data.get("pagination") or {}, "pagination"),
                "fields": {
                    name: Field.load(value, f"fields.{name}") for name, value in columns.items()
                },
                "rules": tuple(
                    Rule.load(rule, f"rules.{number}") for number, rule in enumerate(rules, 1)
                ),
            }
        )
        description._check()
        return description

    def _check(self):
        for name in ("url", "delimiter", "encoding", "records"):
            _text(getattr(self, name), name)
        try:
            parts = urlsplit(self.url)
            parts.port  # noqa: B018 - raises if it is not a number
        except ValueError:
            raise DescriptionError("url", "is not a valid address.") from None
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise DescriptionError("url", "must start with https://.")
        if parts.username is not None or parts.password is not None:
            raise DescriptionError("url", "must not hold a user name or a password.")
        if parts.fragment:
            raise DescriptionError("url", "must not hold a '#'.")
        _texts(self.params, "params")
        _texts(self.headers, "headers")
        for name, value in self.headers.items():
            if not name.isascii() or any(char in name + value for char in "\r\n"):
                raise DescriptionError("headers", f"'{name}' is not a valid header.")
            if name.lower() in ("host", "content-length", "transfer-encoding", "connection"):
                raise DescriptionError("headers", f"'{name}' cannot be chosen.")
        _one_of(self.format, FORMATS, "format")
        if len(self.delimiter) != 1:
            raise DescriptionError("delimiter", "must be one character.")
        try:
            "".encode(self.encoding)
        except LookupError:
            raise DescriptionError("encoding", "is not a known encoding.") from None
        if isinstance(self.pause, bool) or not isinstance(self.pause, int | float):
            raise DescriptionError("pause", "must be a number of seconds.")
        if not 0 <= self.pause <= 60:
            raise DescriptionError("pause", "must be from 0 to 60 seconds.")
        if self.format == "csv" and self.pagination.kind in ("cursor", "next"):
            raise DescriptionError("pagination.kind", "a CSV file cannot say what comes next.")
        # The key would be sent twice, and shown with the address.
        given = {*self.params, *dict(parse_qsl(parts.query, keep_blank_values=True))}
        if self.auth.kind == "query" and self.auth.name in given:
            raise DescriptionError(
                "auth.name", f"'{self.auth.name}' is already a parameter: remove it there."
            )
