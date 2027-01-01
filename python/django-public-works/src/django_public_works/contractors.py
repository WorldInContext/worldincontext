"""Who was chosen to do the works, as the source states it. Never a private person."""

from collections.abc import Iterable
from dataclasses import dataclass

from django.utils.translation import gettext


@dataclass(frozen=True, kw_only=True)
class Contractor:
    """A company, with its code in an official register, such as ``siren``, if it is known."""

    name: str
    scheme: str = ""
    code: str = ""


def as_json(contractors: Iterable[Contractor]) -> list[dict]:
    return [{"name": c.name, "scheme": c.scheme, "code": c.code} for c in contractors]


def problem(rows) -> str | None:
    """Why the JSON of a work is not a list of contractors, or None."""
    if not isinstance(rows, list):
        return gettext("The contractors must be a list.")
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"name", "scheme", "code"}:
            return gettext("A contractor has a name, a scheme and a code, and nothing else.")
        if not all(isinstance(value, str) for value in row.values()):
            return gettext("The name, the scheme and the code of a contractor are texts.")
        if not row["name"].strip():
            return gettext("A contractor must have a name.")
        if bool(row["scheme"]) != bool(row["code"]):
            return gettext("The code of a contractor needs its scheme: %(name)s") % {
                "name": row["name"]
            }
    return None
