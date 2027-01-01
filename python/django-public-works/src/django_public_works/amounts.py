"""Amounts of money, as the source states them. Nothing here converts, adds or estimates."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from django.utils.translation import gettext

_CURRENCY = re.compile(r"[A-Z]{3}")
_NUMBER = re.compile(r"-?\d{1,20}(\.\d{1,6})?")


@dataclass(frozen=True, kw_only=True)
class Amount:
    """``kind`` is the code of an ``AmountKind``: a planned cost is not a final cost."""

    kind: str
    value: Decimal
    #: ISO 4217.
    currency: str
    #: Whether taxes are in it. None if the source does not say.
    with_tax: bool | None = None

    def as_json(self):
        return {
            "kind": self.kind,
            "value": f"{self.value:f}",  # A JSON number could be rounded.
            "currency": self.currency,
            "with_tax": self.with_tax,
        }


def as_json(amounts: Iterable[Amount]) -> list[dict]:
    return [amount.as_json() for amount in amounts]


def problem(rows, kinds) -> str | None:
    """Why the JSON of a work is not a list of amounts whose kind is in ``kinds``, or None."""
    if not isinstance(rows, list):
        return gettext("The amounts must be a list.")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"kind", "value", "currency", "with_tax"}:
            return gettext(
                "An amount has a kind, a value, a currency and with_tax, and nothing else."
            )
        if row["kind"] not in kinds:
            return gettext("Unknown kind of amount: %(kind)s") % {"kind": row["kind"]}
        if row["kind"] in seen:
            return gettext("Two amounts of the same kind: %(kind)s") % {"kind": row["kind"]}
        seen.add(row["kind"])
        if not isinstance(row["value"], str) or not _NUMBER.fullmatch(row["value"]):
            return gettext("Not an exact amount, in a string: %(value)s") % {
                "value": repr(row["value"])
            }
        if not isinstance(row["currency"], str) or not _CURRENCY.fullmatch(row["currency"]):
            return gettext("Not an ISO 4217 currency: %(currency)s") % {
                "currency": repr(row["currency"])
            }
        if row["with_tax"] not in (True, False, None):
            return gettext("with_tax is true, false or null.")
    return None
