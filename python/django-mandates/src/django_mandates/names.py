"""Compare the names of people as different sources write them."""

import re
import unicodedata


def name_words(name: str) -> frozenset[str]:
    """What identifies a name, whatever its accents, its capitals and the order of its words."""
    plain = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter))
    return frozenset(re.findall(r"\w+", plain))


def same_name(one: frozenset[str], other: frozenset[str]) -> bool:
    """Whether two sets of words can name one person: one may leave out a middle name.

    It is only a hint. Use it for two people already known to hold the same office together.
    """
    return bool(one and other) and (one == other or (len(one & other) > 1 and _nested(one, other)))


def _nested(one, other):
    return one <= other or other <= one
