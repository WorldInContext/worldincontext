"""Find the persons of the back office that a register speaks of."""

import re
import unicodedata
from collections import defaultdict

from django_organizationatlas.managers.reference import IDENTIFIER_CATEGORY
from django_organizationatlas.models import (
    OrganizationAtlasPartyRole,
    OrganizationAtlasPerson,
    OrganizationAtlasPersonData,
)

#: What the source of the careers calls the Senate.
_SENATE = "SENAT"


def recognise(senators):
    """The person of each senator, by code.

    A name is not enough. Here two official lists both say that this person was a senator, was
    born on this day and has this name, and nobody else in either list answers to that.
    """
    here = defaultdict(set)
    seats = OrganizationAtlasPartyRole.objects.filter(metadata__body_type=_SENATE)
    people = OrganizationAtlasPerson.objects.filter(
        pk__in=seats.of_people().values("party_object_id"), birth_date_precision=""
    )
    for person in people.exclude(birth_date=None):
        here[_plain(person.first_name, person.last_name), person.birth_date].add(person.pk)
    there = defaultdict(set)
    for senator in senators:
        there[_plain(senator.given_name, senator.family_name), senator.birth_date].add(senator.code)
    return {
        codes.pop(): here[identity].pop()
        for identity, codes in there.items()
        if len(codes) == len(here.get(identity, ())) == 1
    }


def known_codes(registers):
    """The codes that the persons have in each of these registers."""
    rows = OrganizationAtlasPersonData.objects.filter(
        data_type__category__name=IDENTIFIER_CATEGORY, data_type__data_type__in=registers
    )
    codes = defaultdict(set)
    for register, code in rows.values_list("data_type__data_type", "value"):
        codes[register].add(code)
    # The main code of a record is not repeated in its data.
    for register, code in OrganizationAtlasPerson.objects.filter(source__in=registers).values_list(
        "source", "code"
    ):
        codes[register].add(code)
    return codes


def _plain(*names):
    """Names without accents, case nor punctuation, which each source writes in its own way."""
    text = unicodedata.normalize("NFKD", "".join(names).casefold())
    return re.sub(r"[^a-z]", "", text)
