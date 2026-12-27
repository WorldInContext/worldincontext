from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction
from django_temporal_core import PartialDate, TemporalRange

from django_organizations.models import (
    Code,
    CodeScheme,
    Lifespan,
    Organization,
    Property,
    Site,
    SiteKind,
    Statement,
)


class Command(BaseCommand):
    help = "Record an invented company that changes its name and moves."

    @transaction.atomic
    def handle(self, **options):
        company = Organization.objects.create(label="Moulins Durand")
        since = TemporalRange(date(1962, 3, 1), PartialDate.open())
        said = {"organization": company, "origin": "demo", "source": "Invented"}
        scheme = CodeScheme.objects.create(key="register", name="Register of the example")
        Code.objects.create(scheme=scheme, code="000000001", valid=since, **said)
        Lifespan.objects.create(valid=since, **said)
        name = Statement.objects.create(
            property=Property.objects.create(key="name", name="Name"),
            value="Moulins Durand",
            valid=since,
            **said,
        )
        name.change(on=date(1995, 1, 1), value="Durand Alimentation")
        site = Site.objects.create(
            kind=SiteKind.objects.create(key="headquarters", name="Headquarters"),
            country="FRA",
            place="Dijon",
            latitude="47.32167",
            longitude="5.04139",
            is_approximate=True,
            valid=since,
            **said,
        )
        site.change(on=date(2004, 9, 1), place="Lyon", latitude="45.75889", longitude="4.84139")
        for day in (date(1980, 1, 1), date(2020, 1, 1)):
            names = Statement.objects.as_of(day).get(organization=company)
            places = Site.objects.as_of(day).get(organization=company)
            self.stdout.write(f"{day.year}: {names} ({places.place})")
