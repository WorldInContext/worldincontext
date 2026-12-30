"""How a French law starts, the same way whichever chamber tells its story."""

from datetime import date

from django_parliament.loading import Step
from django_parliament.models import TextStep

#: Since then, the article 1 of the civil code gives a simple rule.
_RULE_FROM = date(2004, 6, 1)
_RULE = (
    "Sauf si elle fixe une autre date, une loi s'applique le lendemain de ce jour. Les parties "
    "qui ont besoin d'un décret attendent ce décret."
)


def sign(day, number):
    title = f"Promulgation de la loi n° {number}" if number else "Promulgation"
    return Step(day, title, TextStep.Kind.ENACTED, "Président de la République")


def publish(day, url):
    """The sources do not give the day from which a law applies: only the rule is told."""
    return Step(
        day,
        "Publication au Journal officiel",
        TextStep.Kind.PUBLISHED,
        detail=_RULE if day >= _RULE_FROM else "",
        url=url,
    )
