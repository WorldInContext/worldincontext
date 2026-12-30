"""The invented career of a member of the demonstration council, for the tests of the API."""

from datetime import date

from django_data_coverage.models import Dataset
from django_organizationatlas.managers.party_role import party_role
from django_organizationatlas.models import (
    OrganizationAtlasOrganization,
    OrganizationAtlasPartyRole,
    OrganizationAtlasPerson,
)
from django_organizationatlas.partial_dates import PartialDate
from django_organizationatlas.services.person_matches import add_person_code

from .loading import ORIGIN

_SOURCE, _OTHER = "demo-careers", "demo-encyclopedia"


def load_people():
    Dataset.objects.create(
        code=_SOURCE,
        name="Invented careers",
        source="Demonstration",
        url="https://example.org/careers",
        license="CC0 1.0",
    )
    # Two sources describe Ada. Her birth date must never leave the back office.
    ada, again = (
        OrganizationAtlasPerson.objects.create(
            first_name="Ada", source=source, code="ada", birth_date=date(1970, 12, 7)
        )
        for source in (_SOURCE, _OTHER)
    )
    council, committee, town, school = (
        OrganizationAtlasOrganization.objects.create(denomination=name, code=name, source=_SOURCE)
        for name in ("Demo council", "Demo budget committee", "Demo town", "Demo school")
    )
    seat = {"legislature": "1", "constituency_department": "Demo valley"}
    held = [
        (ada, council, "councillor", "Councillor", "2019-05-26", "", True, seat),
        (ada, committee, "member", "Member", "2019-06-01", "2020-01-31", False, {}),
        # The first source says it too, with more details: only that one is shown.
        (again, council, "councillor", "council member", "2019", "", True, {}),
        (again, town, "mayor", "Mayor", "2001-03", "2008", True, {}),
        (
            again,
            school,
            "student",
            "Master, law",
            "",
            "1994",
            False,
            {"class_name": "Class of 1994"},
        ),
    ]
    for person, organization, role, title, start, end, is_main, details in held:
        row = OrganizationAtlasPartyRole(
            party=person,
            subject=organization,
            role=party_role(role),
            title=title,
            is_main=is_main,
            source=person.source,
            metadata=details,
        )
        if start:
            row.start = PartialDate.parse(start)
        if end:
            row.end = PartialDate.parse(end)
        row.save()
    # The code of Ada in the votes.
    add_person_code(ada, "demo", "0", source=ORIGIN)
    again.refresh_from_db()
    again.same_as = ada
    again.save()
