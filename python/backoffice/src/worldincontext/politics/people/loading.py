"""Record persons with OrganizationAtlas, each as its source describes it."""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django_organizationatlas.managers.party_role import PARTY_ROLE_CATEGORY
from django_organizationatlas.models import OrganizationAtlasPerson, OrganizationAtlasReference
from django_organizationatlas.services.person_matches import add_person_code
from django_organizationatlas.services.person_sources import UnknownPerson, import_person
from django_organizationatlas.services.reference import import_library_fixture, resolve_fixture
from providerkit.api import ApiError

#: Source of the codes that the project itself gives.
ORIGIN = "worldincontext"
#: After how many persons in a row without an answer to stop asking.
_PATIENCE = 5
_ROLES, _SUFFIX = "autres/party_role_ref.csv", "_ref.csv"


@dataclass(frozen=True)
class PersonFact:
    source: str
    code: str
    #: Says when to read the person again.
    digest: str
    #: Who gives a code to this person in the rest of the project, and which one. It leads from a
    #: vote to a career.
    known_as: tuple[str, str] | None = None


class PersonLoader:
    """A sink that asks OrganizationAtlas to read again the persons that changed.

    The library compares each value with the last import, so a correction made by hand stays
    until the source says something new.
    """

    def __init__(self):
        #: How many persons in a row had no answer.
        self.silent = 0

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge. Someone who leaves the source is kept."""
        written, failures = {}, {}
        for facts in (changes.updated, changes.created):
            for key, fact in facts.items():
                if self.silent == _PATIENCE:
                    failures[key] = "Not asked: the source no longer answers."
                    continue
                try:
                    result = import_person(fact.source, fact.code, follow=False)
                    if fact.known_as:
                        _name(result.person, *fact.known_as)
                except ValidationError as error:
                    failures[key] = " ".join(error.messages)
                except (DatabaseError, UnknownPerson) as error:
                    failures[key] = str(error).strip()
                except ApiError as error:
                    failures[key] = str(error)
                    self.silent += 1
                else:
                    self.silent = 0
                    if result.unanswered:
                        # What it gave is recorded. The next run asks for the rest.
                        failures[key] = "; ".join(result.errors)
                        continue
                    if result.errors:
                        # The rest is recorded: with a key of its own, this does not undo it.
                        failures[f"{key}/incomplete"] = "; ".join(result.errors)
                    written[key] = f"atlas-person:{result.person.pk}"
        return written, failures


@dataclass(frozen=True)
class CodeFact:
    """The code that someone else gives to a person of the back office."""

    person: int
    scheme: str
    code: str


class CodeLoader:
    """A sink that adds codes to persons. One that is no longer given stays."""

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        written = {}
        for facts in (changes.updated, changes.created):
            people = OrganizationAtlasPerson.objects.in_bulk({f.person for f in facts.values()})
            for key, fact in facts.items():
                _name(people[fact.person], fact.scheme, fact.code)
                written[key] = f"atlas-person:{fact.person}"
        return written, {}


def _name(person, scheme, code):
    add_person_code(person, scheme, code, source=ORIGIN, country_code=person.country_code)


def ensure_roles():
    """Load the list of roles that gives each title its meaning, once: it can then be changed."""
    roles = OrganizationAtlasReference.objects.filter(category__name=PARTY_ROLE_CATEGORY)
    if not roles.exclude(variants="").exists():
        import_library_fixture(resolve_fixture(_ROLES, _SUFFIX), _SUFFIX)
