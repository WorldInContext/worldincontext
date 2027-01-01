"""The names of the database in the other languages."""

import re

import pytest
from django.apps import apps
from django.core.management import call_command
from django.db import transaction
from django.urls import reverse
from django_data_bridge import get_pipelines
from django_indicators.models import IndicatorDisplay

from worldincontext import wording
from worldincontext.configured.catalogue import get_descriptions
from worldincontext.nature.climate.pipelines import _CELLS
from worldincontext.progress.collect import known_topics
from worldincontext.providers import (
    census,
    census_divisions_population,
    destatis,
    french_elections,
    french_referendums,
    german_elections,
    german_parties,
    german_places,
    german_state_elections,
    insee,
    insee_communes,
    insee_divisions,
    united_nations,
    us_elections,
)
from worldincontext.themes import LINES
from worldincontext.wording.models import Translation

#: What the application shows of what the imports prepare. The names of the sources, of the votes,
#: of the laws and of the events stay in the language of the source.
SHOWN = {
    "django_biographies.Domain": ["name", "description"],
    "django_events.Category": ["name", "description"],
    "django_heritage.Kind": ["name", "description"],
    "django_indicators.Dimension": ["name"],
    "django_indicators.DimensionValue": ["name"],
    "django_indicators.IndicatorDefinition": ["definition"],
    "django_indicators.Unit": ["name", "symbol"],
    "django_infrastructures.Category": ["name"],
    "django_infrastructures.Kind": ["name", "description", "unit"],
    "django_links.Kind": ["name", "reverse_name", "description", "theme", "unit"],
    "django_mandates.Role": ["name"],
    "django_parliament.Chamber": ["name"],
    "django_public_works.AmountKind": ["name", "description"],
    "django_temporal_core.Source": ["note"],
}


def _shown():
    """Each French text that comes with the product, and where it is from."""
    for line in LINES:
        yield "line", line.name
        yield from (("sector", sector) for sector in line.sectors)
    yield from (("topic", topic.name) for topic in known_topics())
    for display in IndicatorDisplay.objects.select_related("indicator"):
        yield "indicator", display.label or display.indicator.name
        yield "theme", display.theme
    for label, fields in SHOWN.items():
        for row in apps.get_model(label)._default_manager.all():
            # A destination of a TGV is the name of a city: only some of them have another one.
            if label.endswith("DimensionValue") and row.dimension.name == "Destination":
                continue
            yield from ((f"{label}.{field}", getattr(row, field)) for field in fields)
    for perspective in apps.get_model("geography.Perspective").objects.all():
        if not perspective.name.startswith("Source seule"):  # For the administrators.
            yield "perspective", perspective.name
    for description in get_descriptions().values():
        yield "counted", description["config"]["fields"]["population"]["constant"]
    for pipeline in get_pipelines().values():
        yield "pipeline", pipeline.name
        for owner in (pipeline, getattr(pipeline, "provider", None)):
            yield from (("counted", getattr(owner, name, "")) for name in ("counted", "population"))
    total = united_nations.UN_TOTAL
    counted = [
        *insee._SERIES.values(),
        *insee_communes._MEASURES.values(),
        insee_divisions._COUNTED,
        insee_divisions._ADDED_UP,
        *(area[2] for area in destatis._AREAS.values()),
        *(words for _, words in census._SCOPES),
        census_divisions_population.RESIDENTS_OF_PART,
        total,
        *(f"{total} ; {scope}" for scope in united_nations._SCOPES.values()),
        f"Moyenne {_CELLS}",
    ]
    yield from (("counted", text) for text in counted)


def _elections():
    """Their names without their year, their parties, and each sentence of their notes."""
    french, german, american = french_elections, german_elections, us_elections
    for kind, (_, name, _) in french._KINDS.items():
        yield f"{name} de {{year}}{' en France' if kind == 'euro' else ''}"
    yield from (kind[1] for kind in german._KINDS.values())
    for _, where in german_places.LAENDER.values():
        yield f"Élections régionales de {{year}} {where}"
    for one in french_referendums._REFERENDUMS:
        yield one.name.replace(str(one.held_on.year), "{year}")
    yield from (choice.name for choice in french_referendums._CHOICES)
    yield from (name for name, _ in german_parties._PARTIES.values())
    yield from (name for name, _ in american._PARTIES.values())
    notes = [
        *(note for _, _, note in french._KINDS.values()),
        *(kind[3] for kind in german._KINDS.values()),
        *german._NOTES.values(),
        french._RUNOFF,
        french._INCOMPLETE,
        german._SECOND_VOTES,
        german._WITHOUT_BERLIN,
        german_state_elections._SEVERAL_VOTES,
        american._NOTE,
        american._LEFT_OUT,
        american._BY_COUNTY,
    ]
    for note in notes:
        yield from re.split(r"(?<=[.!?]) ", note)


def test_the_elections_are_in_english():
    """All but the French parties, that keep their name."""
    known = wording.get_translations()["en"]
    assert not {text for text in _elections() if text and text not in known}


@pytest.mark.django_db
def test_every_text_of_the_product_is_in_english():
    for pipeline in get_pipelines().values():
        with transaction.atomic():
            pipeline.prepare()
    call_command("add_catalogue")
    known = wording.get_translations()["en"]
    missing = {text: origin for origin, text in _shown() if text and text not in known}
    assert not missing, "Add them to src/worldincontext/wording/translations/en.json"


@pytest.mark.django_db
def test_an_update_keeps_what_an_administrator_wrote(admin_client, monkeypatch, capsys):
    def deliver(**texts):
        monkeypatch.setattr(wording, "get_translations", lambda: {"en": texts})
        monkeypatch.setattr(
            "worldincontext.management.commands.add_translations.get_translations",
            wording.get_translations,
        )
        call_command("add_translations")
        return dict(Translation.objects.values_list("text", "translation"))

    first = {"Santé": "Health", "Emploi": "Jobs", "Climat": "Climate"}
    assert deliver(**first) == first
    page = reverse(
        "admin:wording_translation_change", args=[Translation.objects.get(text="Santé").pk]
    )
    answer = admin_client.post(page, {"translation": "Health care"})
    assert answer.status_code == 302

    capsys.readouterr()
    assert deliver(Santé="Health", Emploi="Employment", Langues="Languages") == {
        "Santé": "Health care",
        "Emploi": "Employment",
        "Langues": "Languages",
    }
    assert "1 translations added, 1 changed, 1 removed." in capsys.readouterr().out


@pytest.mark.django_db
def test_an_administrator_translates_their_own_texts(admin_client):
    form = {"language": "en", "text": "Mon thème", "translation": "My theme"}
    add = reverse("admin:wording_translation_add")
    assert admin_client.post(add, form).status_code == 302
    assert admin_client.post(add, form).status_code == 200  # Already there.
    call_command("add_translations")
    assert Translation.objects.get(text="Mon thème").translation == "My theme"
