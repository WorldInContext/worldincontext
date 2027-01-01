from datetime import date

from academy.data import load_biographies
from atlas.management.commands.demo import Command as Outlines
from ballot.data import load_elections
from chronicle.data import load_events
from council.data import load as load_council
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django_data_coverage.models import (
    Authority,
    CoveragePolicy,
    CoverageRecord,
    Dataset,
    Role,
    SourceRule,
    Stage,
)
from django_geography_core.models import Territory
from django_temporal_core.models import Source
from embassy.data import load_links
from museum.data import load_sites
from roadworks.data import load_infrastructures
from samples.data import load_population
from townhall.data import load_works

from worldincontext.economy.companies.demo import load_companies
from worldincontext.geography.emblems.demo import load_emblems
from worldincontext.politics.government.sample import load_government
from worldincontext.politics.parliament.publication import publish_parliament
from worldincontext.politics.people.demo import load_people
from worldincontext.progress.pipelines import record_progress
from worldincontext.publication import publish
from worldincontext.search.pipelines import record_search


class Command(BaseCommand):
    help = (
        "Load hand-drawn outlines, the population and leaders of France in 1980 and 2020, "
        "its flag, made-up works, elections, events, infrastructures, sites, people "
        "and links, and an invented council."
    )

    @transaction.atomic
    def handle(self, **options):
        Outlines(stdout=self.stdout).handle()  # refuses to run twice
        france = Territory.objects.get(label="France")
        east = Territory.objects.get(label="Allemagne de l'Est")
        west = Territory.objects.get(label="Allemagne de l'Ouest")

        CoveragePolicy.objects.create(
            domain="population", capability="open_profile", granularity="country"
        )
        insee, world_bank = (
            publish(series.source, granularity="country")
            for series in load_population(key=str(france.pk))
        )
        population = {"domain": "population", "subject_kind": "territory"}
        SourceRule.objects.create(
            dataset=insee,
            subject_key=str(france.pk),
            authority=Authority.OFFICIAL,
            note="France: Insee is its national statistics office.",
            **population,
        )
        SourceRule.objects.create(
            dataset=world_bank,
            authority=Authority.INTERNATIONAL,
            support=Role.VALIDATION,
            **population,
        )

        load_council("territory", str(france.pk))
        publish_parliament(Source.objects.get(code="demo-minutes"))

        announced = Dataset.objects.create(code="demo-announced", name="Announced only")
        announced.replace_coverage(
            [
                CoverageRecord(
                    domain="population",
                    subject_kind="territory",
                    subject_key=str(west.pk),
                    granularity="country",
                    valid_from=date(1980, 1, 1),
                    valid_to=date(1981, 1, 1),
                    stage=Stage.ANNOUNCED,
                )
            ]
        )
        load_emblems(france)
        load_government(str(france.pk))
        load_companies()
        load_people()
        load_works()
        load_elections(kind="territory", country=str(france.pk))
        load_events()
        load_sites()
        load_biographies()
        load_infrastructures()
        load_links(
            [("territory", str(country.pk), country.label) for country in (france, west, east)]
        )
        call_command("add_translations", stdout=self.stdout)
        record_progress("demo")
        record_search("demo")
        self.stdout.write(f"France: {france.pk}")
