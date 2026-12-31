"""The days from which laws apply, with invented laws."""

import io
import tarfile
from datetime import date

import pytest
from django.core.management import call_command
from django_data_bridge.models import Snapshot
from django_parliament.loading import ParliamentLoader, TextFact
from django_parliament.models import Chamber, Text, TextStep
from django_temporal_core.models import Source

from worldincontext.providers import legi
from worldincontext.providers.legi import LegiProvider

NEVER = "2999-01-01"


def law(number, start, *articles, nature="LOI", published="2020-01-09"):
    """The files about a law. Those of an article tell all its versions."""
    files = [
        (
            "texte/struct",
            f"<TEXTELR><META><META_COMMUN><NATURE>{nature}</NATURE></META_COMMUN><META_SPEC>"
            f"<META_TEXTE_CHRONICLE><CID>JORFTEXT{number}</CID><NUM>{number}</NUM><DATE_PUBLI>"
            f"{published}</DATE_PUBLI></META_TEXTE_CHRONICLE></META_SPEC></META><VERSIONS><VERSION>"
            f'<LIEN_TXT debut="{NEVER}"/></VERSION><VERSION><LIEN_TXT debut="{start}"/></VERSION>'
            "</VERSIONS></TEXTELR>",
        ),
        ("texte/version", f"<NATURE>{nature}</NATURE> is not read"),
    ]
    for name, origin, *days in articles:
        versions = "".join(
            f'<VERSION><LIEN_ART debut="{day}" origine="LEGI"/></VERSION>' for day in days
        )
        files.append(
            (
                "article/LEGI",
                f"<ARTICLE><META><META_SPEC><META_ARTICLE><NUM>{name}</NUM></META_ARTICLE>"
                f'</META_SPEC></META><CONTEXTE><TEXTE cid="JORFTEXT{number}" nature="{nature}" '
                f'num="{number}" date_publi="{published}"/></CONTEXTE><VERSIONS>{versions}<VERSION>'
                f'<LIEN_ART debut="{NEVER}" origine="{origin}"/></VERSION></VERSIONS></ARTICLE>',
            )
        )
    return files


def packed(*laws):
    file = io.BytesIO()
    with tarfile.open(fileobj=file, mode="w:gz") as archive:
        for position, (kind, text) in enumerate(item for files in laws for item in files):
            member = tarfile.TarInfo(f"legi/global/{kind}/{position}.xml")
            member.size = len(text.encode())
            archive.addfile(member, io.BytesIO(text.encode()))
    return file.getvalue()


@pytest.fixture
def site(monkeypatch):
    """The files of the server, by name, and those that were asked."""
    files = {
        "LEGI_20200101-200000.tar.gz": b"Already in the whole database",
        "Freemium_legi_global_20200201-120000.tar.gz": packed(
            law(
                "2020-1",
                "2022-05-01",  # A later version
                ("1", "JORF", "2020-01-10", "2022-05-01"),
                ("2", "JORF", NEVER),
                ("3", "JORF", "2021-01-01"),
                ("4", "LEGI", "2025-01-01"),  # Added by another law
            ),
            law("2020-2", "2222-02-22"),
            law("2020-3", "2020-01-20", nature="DECRET"),
            law("2020-4", "2020-01-20"),
            law("99-1", "1999-01-20", published="1999-01-20"),
        ),
        "LEGI_20200202-200000.tar.gz": packed(law("2020-2", "2022-01-01")),
    }
    asked = []

    def download(url, path, **options):
        asked.append(url.rpartition("/")[2])
        path.write_bytes(files[asked[-1]])

    class Page:
        def __init__(self, url, timeout):
            self.text = "".join(f'<a href="{name}">{name}</a>' for name in files)

        def raise_for_status(self):
            pass

    monkeypatch.setattr(legi, "download", download)
    monkeypatch.setattr(legi.requests, "get", Page)
    return files, asked


@pytest.fixture
def laws(world_loaded):
    """What the import of the Senate would have left."""
    Chamber.objects.create(code="senat", name="Sénat")
    Source.objects.create(code="senat", name="Sénat")
    loader = ParliamentLoader("senat")
    loader.source_id = Source.objects.get(code="senat").pk
    loader.chambers, loader.found, loader.added = {"senat": Chamber.objects.get().pk}, {}, []
    for number in ("2020-1", "2020-2"):
        loader._write_text(
            TextFact(chamber="senat", code=number, title=number, law_number=number), None
        )


def test_the_days_of_a_law_and_of_its_articles(site, tmp_path):
    provider = LegiProvider()
    provider.fetch(provider.describe(), tmp_path / "laws")
    first, second, third = provider.read(tmp_path / "laws")
    assert (first.law_number, second.law_number, third.law_number) == ("2020-1", "2020-2", "2020-4")
    start, later = first.steps
    assert (start.happened_on, start.kind) == (date(2020, 1, 10), TextStep.Kind.IN_FORCE)
    assert "plus tard" in start.detail and "pas de date pour 1 article (2)." in start.detail
    # The article 3-1 was added by another law.
    assert (later.happened_on, later.title) == (
        date(2021, 1, 1),
        "Entrée en vigueur de 1 article (3)",
    )
    assert start.url.endswith("/jorf/id/JORFTEXT2020-1")
    assert second.steps[0].happened_on == date(2022, 1, 1)


@pytest.mark.django_db
def test_only_the_changes_are_asked_again(site, laws, monkeypatch):
    # What the senate gives is already there.
    monkeypatch.setattr("worldincontext.politics.parliament.pipelines.Legi.needs", ())
    files, asked = site
    call_command("run_pipeline", "legi")
    assert asked == ["Freemium_legi_global_20200201-120000.tar.gz", "LEGI_20200202-200000.tar.gz"]
    assert set(TextStep.objects.values_list("text__law_number", "happened_on")) == {
        ("2020-1", date(2020, 1, 10)),
        ("2020-1", date(2021, 1, 1)),
        ("2020-2", date(2022, 1, 1)),
    }
    files["LEGI_20200203-200000.tar.gz"] = packed(law("2020-2", "2023-01-01"))
    asked.clear()
    call_command("run_pipeline", "legi")
    assert asked == ["LEGI_20200203-200000.tar.gz"]
    changed = Text.objects.get(law_number="2020-2")
    assert changed.steps.get().happened_on == date(2023, 1, 1)
    assert Snapshot.objects.exclude(file="").count() == 1
