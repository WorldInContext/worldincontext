"""What a ``search`` module uses to say what readers can find in its package.

Such a module has one function, ``collect(reference)``, that yields ``Found``. ``reference`` is the
key of the map of the countries. It is enough to add a kind of result: the table, the query and the
API know none of them. The application must know how to open it.
"""

import math
import pkgutil
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from importlib import import_module
from importlib.util import find_spec

from django_public_works.text import searchable

import worldincontext

#: The language of the names, when they are known in it.
LANGUAGE = "fr"
NAME_LENGTH = 500


@dataclass(frozen=True, kw_only=True)
class Found:
    """See ``models.Entry``."""

    kind: str
    key: str
    name: str
    #: The other names that lead to it, such as those in other languages.
    other_names: tuple[str, ...] = ()
    nature: str = ""
    detail: str = ""
    translations: dict[str, tuple[str, str]] = field(default_factory=dict)
    weight: int = 0
    first_day: date | None = None
    last_day: date | None = None

    @property
    def spellings(self) -> str:
        """Empty if there is nothing to type, as for a name without any letter."""
        written = (searchable(name) for name in (self.name, *self.other_names))
        names = dict.fromkeys(name for name in written if name)
        return f"|{'|'.join(names)}|" if names else ""


def weigh(count, *, least=0) -> int:
    """The weight of what has ``count`` inhabitants or employees: 600 for a million."""
    return max(least, min(899, round(100 * math.log10(max(float(count or 1), 1)))))


def collect(reference: str) -> Iterator[Found]:
    """Ask every ``worldincontext.**.search`` module."""
    for package in pkgutil.walk_packages(worldincontext.__path__, "worldincontext."):
        path = f"{package.name}.search"
        if package.ispkg and package.name != "worldincontext" and find_spec(path):
            yield from import_module(path).collect(reference)
