"""Sample data: an invented town, and what two sources say about its mayors."""

from datetime import date
from types import SimpleNamespace

from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_mandates.loading import TermFact, TermLoader
from django_mandates.models import IdentifierScheme, Role

STILL = PartialDate.open()


def term(person, start, end=STILL, **changes):
    values = {
        "role": "mayor",
        "subject_kind": "town",
        "subject_key": "springfield",
        "office_name": "Mayor of Springfield",
        "person": person,
        "valid": TemporalRange(start, end),
    }
    return TermFact(**values | changes)


def load(source, targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return TermLoader(source).apply(SimpleNamespace(**empty | changes), targets or {})


def load_vocabulary():
    Role.objects.create(key="mayor", name="Mayor", position=10)
    Role.objects.create(key="councillor", name="Town councillor", position=20)
    IdentifierScheme.objects.create(key="register", name="Register of the elected")
    for code, name in (("town-hall", "Records of the town hall"), ("gazette", "The Gazette")):
        Source.objects.create(code=code, name=name, publisher=name)


def load_town():
    load_vocabulary()
    councillor = {
        "role": "councillor",
        "is_shared": True,
        "office_name": "Council of Springfield",
    }
    load(
        "town-hall",
        created={
            "ada": term("Ada Stone", date(2014, 4, 1), date(2020, 5, 25)),
            "ben": term("Ben Hill", date(2020, 5, 25), codes=(("register", "R7"),)),
            "ada-council": term(
                "Ada Stone", date(2014, 4, 1), title="Roads and bridges", **councillor
            ),
            "cleo-council": term("Cleo Marsh", date(2020, 5, 25), title="Schools", **councillor),
        },
    )
    load(
        "gazette",
        created={
            "stone": term("STONE Ada", PartialDate.year(2014), date(2020, 5, 25)),
            "old": term("Dora Reed", date(2001, 3, 20), PartialDate.year(2014)),
        },
    )
