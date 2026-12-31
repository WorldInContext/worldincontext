"""The largest fortunes, from a page and answers with the form of the real ones."""

import re

import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_links.models import Kind, Link
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.economy.fortunes import topics as fortune_topics
from worldincontext.links import topics as link_topics
from worldincontext.progress.collect import EntryInfo, World
from worldincontext.providers import wikipedia_fortunes
from worldincontext.providers.wikidata_fortunes import WikidataFortunesProvider
from worldincontext.providers.wikipedia_fortunes import WikipediaFortunesProvider


@pytest.fixture
def places(world_loaded):
    iso = CodeScheme.objects.create(key="iso-3166-1-alpha-3", name="iso")
    for label, code in (("France", "FRA"), ("Canada", "CAN"), ("États-Unis", "USA")):
        TerritoryCode.objects.create(
            territory=Territory.objects.create(label=label),
            scheme=iso,
            code=code,
            valid=TemporalRange(PartialDate.year(1800), PartialDate.open()),
            source="test",
        )


def links(kind):
    found = Link.objects.current().filter(kind__code=kind).select_related("origin", "destination")
    return sorted(
        (link.origin.label, link.destination.label, str(link.valid), link.value, link.title)
        for link in found
    )


def reasons():
    return " ".join(Issue.objects.values_list("reason", flat=True))


# --- Wikipedia ------------------------------------------------------------------------------


def page(title):
    return f'<a href="/wiki/{title.replace(" ", "_")}" title="{title}">{title}</a>'


def row(rank, name, worth, countries):
    flag = '<span class="flagicon"><img alt="" src="flag.png">&#160;</span>'
    return (
        f'<tr><td><span data-sort-value="700{rank}♠">{rank}</span> <img alt="Steady"></td>'
        f"<td>{name}<sup><a href='#note'>[1]</a></sup></td><td>${worth}&#160;billion </td>"
        f"<td>54</td><td>{'<br>'.join(flag + country for country in countries)}</td>"
        "<td><a href='/wiki/Demo'>Demo</a></td></tr>"
    )


def section(anchor, *rows):
    names = ("No.", "Name", "<a href='/wiki/Net_worth'>Net worth</a> (USD)", "Age", "Nationality")
    head = "".join(f"<th>{name}</th>" for name in (*names, "Source(s) of wealth"))
    return (
        f'<div><h3 id="{anchor}">{anchor}</h3></div><p>A <b>note</b>.</p>'
        f"<table class='wikitable'><tbody><tr>{head}</tr>{''.join(rows)}</tbody></table>"
    )


ROWS = (
    row(1, page("Ann Demo"), "839", ["Canada", page("United States")]),
    row(2, f"{page('Bernard Demo')} &amp; family", "17.5", [page("France")]),
    row(3, f"{page('Karl Demo')} and {page('Theo Demo')}", "9", [page("France")]),
    # The link of a family leads to its company, or to one of them.
    row(4, page("Ann Demo").replace(">Ann Demo<", ">Demo family<"), "8", ["United States"]),
    row(5, "Haruiko Demo", "7", ["Atlantis"]),
)
ITEMS = {"Ann Demo": "Q1", "Bernard Demo": "Q2", "Karl Demo": "Q3", "Theo Demo": "Q4"}


@pytest.fixture
def wikipedia(monkeypatch):
    # The heading of the first table covers several years, but its list is of the first one.
    pages = {"text": section("1987–1989", ROWS[0]) + section("2026", *ROWS) + "<h2 id='Notes'>"}

    def answer(session, url, query):
        if query["action"] == "parse":
            return {"parse": {"text": pages["text"]}}
        return {
            "query": {
                "redirects": [{"from": "Bernard Demo", "to": "Bernard Demo (businessman)"}],
                "pages": [
                    {
                        "title": title.replace("Bernard Demo", "Bernard Demo (businessman)"),
                        "pageprops": {"wikibase_item": item},
                    }
                    for title, item in ITEMS.items()
                ],
            }
        }

    def ask(self, session, query):
        return [] if "Q8436" in query else [{"item": item} for item in ITEMS.values()]

    monkeypatch.setattr(wikipedia_fortunes, "_answer", answer)
    monkeypatch.setattr(wikipedia_fortunes, "_YEARS", 2)
    monkeypatch.setattr(wikipedia_fortunes, "_ROWS", 1)
    monkeypatch.setattr(WikipediaFortunesProvider, "_ask", ask)
    monkeypatch.setattr(
        WikipediaFortunesProvider, "_labels", lambda self, session, items: {"Q1": "Anne Demo"}
    )
    return pages


def test_the_first_ten_of_a_year_are_tied_to_their_countries(places, wikipedia):
    call_command("run_pipeline", "largest-fortunes")
    year, first = "[2026-01-01, 2027-01-01)", (839 * 10**9, "n° 1 mondial")
    found = [link for link in links("fortune") if link[2] == year]
    assert found == [
        ("Canada", "Anne Demo", year, *first),
        ("France", "Bernard Demo", year, 17_500_000_000, "n° 2 mondial, famille comprise"),
        ("France", "Karl Demo et Theo Demo", year, 9 * 10**9, "n° 3 mondial"),
        ("États-Unis", "Anne Demo", year, *first),
        ("États-Unis", "famille Demo", year, 8 * 10**9, "n° 4 mondial"),
    ]
    ranking = [link for link in links("world-fortune-ranking") if link[2] == year]
    # Once each, whatever the number of their countries, and even without a known one.
    assert [link[0] for link in ranking] == [
        "Anne Demo", "Bernard Demo", "Haruiko Demo", "Karl Demo et Theo Demo", "famille Demo",
    ]  # fmt: skip
    assert {link[1] for link in ranking} == {"Dix premières fortunes du monde"}
    assert "Atlantis" in reasons()
    assert {link[2][:5] for link in links("fortune")} == {"[1987", "[2026"}
    parties = Link.objects.current().values_list("destination__label", "destination__kind")
    assert set(parties) >= {("Anne Demo", "person"), ("famille Demo", "organization")}


def test_a_page_of_another_form_changes_nothing(places, wikipedia):
    call_command("run_pipeline", "largest-fortunes")
    wikipedia["text"] = section("2026", *ROWS).replace("Net worth", "Wealth")
    with pytest.raises(Exception, match="not recognised"):
        call_command("run_pipeline", "largest-fortunes", "--force")
    assert len(links("fortune")) == 7


def test_the_progress_counts_the_fortunes_once(places, wikipedia, monkeypatch):
    call_command("run_pipeline", "largest-fortunes")
    monkeypatch.setattr(World, "find", lambda self, key: (key, "country"))

    def counts(module):
        entries = [item for item in module.collect(World()) if isinstance(item, EntryInfo)]
        return sorted((item.topic, item.items) for item in entries)

    assert counts(fortune_topics) == [("fortunes", 2), ("fortunes", 2), ("fortunes", 3)]
    assert counts(link_topics) == []


# --- Wikidata -------------------------------------------------------------------------------


def worth(item, amount, day, **more):
    return {"item": item, "amount": str(amount), "time": f"{day}T00:00:00Z", "isBest": "0", **more}


def tie(name, person, organization, *, best="true", start=None, end=None):
    found = {"person": person, "organization": organization, "best": best}
    if start:
        found |= {"start": f"{start}T00:00:00Z", "startPrecision": "11"}
    if end:
        found |= {"end": f"{end}T00:00:00Z", "endPrecision": "11"}
    return name, found


WORTH = [
    worth("Q1", 11 * 10**9, "2025-01-01"),
    # The last one of the year is kept.
    worth("Q1", 12 * 10**9, "2025-06-01", page="https://example.org/ann"),
    worth("Q1", 5 * 10**9, "2020-01-01"),
    worth("Q1", 5 * 10**9, "0024-01-01"),
    worth("Q5", 2 * 10**9, "2021-01-01"),
    worth("Q6", 3 * 10**9, "2022-01-01"),
]
TIES = [
    # On the page of the company, then on the one of the person.
    tie("P127", "Q1", "Q100"),
    tie("P1830", "Q1", "Q100"),
    tie("P112", "Q1", "Q100", start="2005-01-01"),
    tie("P169", "Q1", "Q100", start="2001-01-01", end="2010-01-01"),
    tie("P488", "Q1", "Q100", start="2010-01-01"),
    tie("P127", "Q1", "Q101", best="false"),
    # A house says where somebody lives.
    tie("P127", "Q1", "Q102"),
    # Someone of the first ten, without an estimate here.
    tie("P112", "Q2", "Q101"),
]
CLASSES = {"Q100": "Q900", "Q101": "Q900", "Q102": "Q901"}
NAMES = {
    "Q1": "Ann Demo", "Q2": "Bernard Demo", "Q5": "Old Demo", "Q6": "Nobody Demo",
    "Q30": "États-Unis", "Q100": "Demo Corp.", "Q101": "Other Corp.",
}  # fmt: skip


@pytest.fixture
def wikidata(monkeypatch):
    def ask(self, session, query):
        asked = set(re.findall(r"wd:(Q\d+)", query))
        if "P2218" in query:
            return WORTH
        if "p:P27 " in query:
            return [{"item": item, "country": "Q30"} for item in ("Q1", "Q5") if item in asked]
        if tied := re.search(r" p:(P\d+) \?s \.", query):
            return [row for one, row in TIES if one == tied[1] and row["person"] in asked]
        if "P31 ?class" in query:
            return [{"item": item, "class": CLASSES[item]} for item in sorted(asked & {*CLASSES})]
        if "P279" in query:
            return [{"class": "Q900"}]
        if "wdt:P298" in query:
            return [{"item": "Q30", "value": "USA"}]
        return [
            {"item": item, "property": name, "time": f"{day}T00:00:00Z", "precision": "11"}
            for item, name, day in (
                ("Q1", "P569", "1970-01-01"),
                ("Q5", "P570", "2019-03-01"),
                ("Q100", "P571", "2000-01-01"),
            )
        ]

    monkeypatch.setattr(WikidataFortunesProvider, "_ask", ask)
    monkeypatch.setattr(
        WikidataFortunesProvider,
        "_labels",
        lambda self, session, items: {item: NAMES[item] for item in items},
    )


def test_a_fortune_leads_to_its_companies(places, wikipedia, wikidata):
    call_command("run_pipeline", "largest-fortunes", "wikidata-fortunes")
    known = Link.objects.current().filter(source__code="wikidata-fortunes", kind__code="fortune")
    assert sorted((str(link.valid)[1:5], link.value // 10**9, link.evidence) for link in known) == [
        ("2020", 5, "https://www.wikidata.org/wiki/Q1#P2218"),
        ("2025", 12, "https://example.org/ann"),
    ]
    # The same person as in the other source: one party has the links of both.
    assert known.first().destination.links_in.current().count() == 6
    assert [link[:2] for link in links("owns-media")] == [("Anne Demo", "Demo Corp.")]
    assert [link[:3] for link in links("founded")] == [
        ("Anne Demo", "Demo Corp.", "[2000-01-01, ..)"),
        ("Bernard Demo", "Other Corp.", "[?, ..)"),
    ]
    assert [(link[2], link[4]) for link in links("leads")] == [
        ("[2001-01-01, 2010-01-02)", "direction générale"),
        ("[2010-01-01, ..)", "présidence"),
    ]
    assert Kind.objects.get(code="fortune").keeps_each_last
    for reason in (
        "0024 is not a year", "after their death", "no present citizenship", "not anymore",
    ):  # fmt: skip
        assert reason in reasons()
