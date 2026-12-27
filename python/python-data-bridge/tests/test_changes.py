from dataclasses import dataclass, field
from datetime import date

import pytest

from data_bridge import Fact, Rejection, compare, fingerprint


@dataclass(frozen=True)
class Price:
    amount: int
    since: date = date(2020, 1, 1)
    shape: bytes = b""
    source: str = field(default="v1", metadata={"fingerprint": False})


def known(**payloads):
    return {key: fingerprint(payload) for key, payload in payloads.items()}


def test_only_what_changed_is_reported():
    changes = compare(
        known(same=Price(1), other=Price(2), gone=Price(3)),
        [Fact("same", Price(1)), Fact("other", Price(20)), Fact("new", Price(4))],
    )
    assert (changes.unchanged, changes.kept) == (1, {"same": Price(1)})
    assert changes.updated == {"other": Price(20)}
    assert changes.created == {"new": Price(4)}
    assert changes.withdrawn == ["gone"]
    assert changes.fingerprints.keys() == {"other", "new"}


def test_a_rejected_fact_is_not_withdrawn():
    changes = compare(known(a=Price(1)), [Rejection("a", "unreadable")])
    assert (changes.withdrawn, changes.updated) == ([], {})
    assert changes.rejected == [Rejection("a", "unreadable")]


def test_a_key_given_twice_keeps_the_first():
    changes = compare({}, [Fact("a", 1), Fact("a", 2)])
    assert changes.created == {"a": 1}
    assert [item.key for item in changes.rejected] == ["a"]


def test_the_fingerprint_follows_the_content_only():
    assert fingerprint(Price(1)) == fingerprint(Price(1, source="v2"))
    assert fingerprint(Price(1)) != fingerprint(Price(1, shape=b"x"))
    assert fingerprint(Price(1)) != fingerprint(Price(1, since=date(2021, 1, 1)))
    assert fingerprint({"a": 1, "b": 2}) == fingerprint({"b": 2, "a": 1})
    with pytest.raises(TypeError, match="set"):
        fingerprint({1})
