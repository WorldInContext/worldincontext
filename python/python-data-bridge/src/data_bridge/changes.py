"""Compare what a source says now with what was recorded from it before."""

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class Fact:
    """One thing a source says.

    ``key`` identifies it from one version of the source to the next. ``payload`` is what the
    destination needs: a dataclass, or anything that JSON can hold.
    """

    key: str
    payload: Any


@dataclass(frozen=True)
class Rejection:
    """Something a source says that cannot be used.

    When ``key`` is that of a fact recorded earlier, that fact is kept as it was.
    """

    key: str
    reason: str


@dataclass
class Changes:
    created: dict[str, Any] = field(default_factory=dict)
    updated: dict[str, Any] = field(default_factory=dict)
    #: Keys that the source no longer mentions.
    withdrawn: list[str] = field(default_factory=list)
    #: Facts that the source still states as they were recorded.
    kept: dict[str, Any] = field(default_factory=dict)
    rejected: list[Rejection] = field(default_factory=list)
    #: Fingerprints of the created and updated facts.
    fingerprints: dict[str, Any] = field(default_factory=dict)

    @property
    def unchanged(self) -> int:
        return len(self.kept)


def _plain(value):
    if is_dataclass(value):
        # A field can opt out, such as a citation that names the version of the source.
        content = {
            item.name: getattr(value, item.name)
            for item in fields(value)
            if item.metadata.get("fingerprint", True)
        }
        return [type(value).__name__, content]
    if isinstance(value, bytes):
        return hashlib.sha256(value).hexdigest()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID | Decimal):  # 0.10 is not 0.1: the source is more precise.
        return str(value)
    raise TypeError(f"Cannot fingerprint a {type(value).__name__}.")


def fingerprint(payload: Any) -> str:
    """A digest that only depends on the content of ``payload``."""
    text = json.dumps(payload, default=_plain, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def compare(
    known: Mapping[str, Any],
    items: Iterable[Fact | Rejection],
    shorten: Callable[[str], Any] = str,
) -> Changes:
    """Sort ``items`` into changes, given the fingerprints already recorded by key.

    ``shorten`` turns a fingerprint into what is recorded, to keep less than its 64 characters.
    """
    changes = Changes()
    seen, rejected = set(), set()
    for item in items:
        if isinstance(item, Rejection):
            changes.rejected.append(item)
            rejected.add(item.key)
            continue
        if item.key in seen:
            changes.rejected.append(Rejection(item.key, "The source gives this key twice."))
            continue
        seen.add(item.key)
        digest = shorten(fingerprint(item.payload))
        if known.get(item.key) == digest:
            changes.kept[item.key] = item.payload
            continue
        target = changes.updated if item.key in known else changes.created
        target[item.key] = item.payload
        changes.fingerprints[item.key] = digest
    changes.withdrawn = [key for key in known if key not in seen and key not in rejected]
    return changes
