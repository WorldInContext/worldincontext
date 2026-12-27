"""Who governed France in 1980 and 2020, according to two sources, for the demonstration."""

from datetime import date
from types import SimpleNamespace

from django_data_coverage.models import Authority, Role
from django_mandates.loading import TermFact, TermLoader
from django_mandates.models import Source
from django_temporal_core import PartialDate, TemporalRange

from .publication import KIND, publish
from .setup import ROLES, ensure_vocabulary

_OPEN = PartialDate.open()
#: Role, person, start, end and title.
_TERMS = [
    ("head-of-state", "Valéry Giscard d'Estaing", date(1974, 5, 27), date(1981, 5, 21), ""),
    ("head-of-state", "Emmanuel Macron", date(2017, 5, 14), _OPEN, ""),
    ("head-of-government", "Raymond Barre", date(1976, 8, 25), date(1981, 5, 21), ""),
    ("head-of-government", "Édouard Philippe", date(2017, 5, 15), date(2020, 7, 3), ""),
    ("head-of-government", "Jean Castex", date(2020, 7, 3), date(2022, 5, 16), ""),
    (
        "government-member",
        "Simone Veil",
        date(1974, 5, 28),
        date(1979, 7, 4),
        "Ministre de la Santé",
    ),
    (
        "government-member",
        "Christian Bonnet",
        date(1977, 3, 30),
        date(1981, 5, 22),
        "Ministre de l'Intérieur",
    ),
    (
        "government-member",
        "Christophe Castaner",
        date(2018, 10, 16),
        date(2020, 7, 6),
        "Ministre de l'Intérieur",
    ),
]


def load_government(territory):
    """The second source only gives years, and does not know the ministers."""
    ensure_vocabulary()
    _load(territory, "demo-decrees", "Décrets (démonstration)", Authority.OFFICIAL, _TERMS)
    years = [
        (role, person.upper(), _year(start), _year(end), title)
        for role, person, start, end, title in _TERMS
        if role != "government-member"
    ]
    _load(territory, "demo-almanac", "Almanach (démonstration)", Authority.COMMUNITY, years)


def _year(bound):
    return PartialDate.year(bound.year) if isinstance(bound, date) else bound


def _load(territory, code, name, authority, terms):
    source = Source.objects.create(code=code, name=name, publisher=name)
    facts = {
        f"{role}/{person}/{start}": TermFact(
            role=role,
            subject_kind=KIND,
            subject_key=territory,
            office_name=f"{ROLES[role][0]} : France",
            is_shared=ROLES[role][2],
            person=person,
            valid=TemporalRange(start, end),
            title=title,
        )
        for role, person, start, end, title in terms
    }
    _, failures = TermLoader(code).apply(
        SimpleNamespace(created=facts, updated={}, withdrawn=[]), {}
    )
    if failures:
        raise RuntimeError(failures)
    publish(source, authority=authority, support=Role.VALIDATION)
