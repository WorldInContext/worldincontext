"""The elections of France since 1999, with a few rows in the form of the real files."""

import json
from types import SimpleNamespace

import pyarrow as pa
import pytest
from data_bridge import Rejection

from worldincontext.politics.elections.records import ElectionRecord, ResultRecord
from worldincontext.providers import french_elections
from worldincontext.providers.french_elections import FrenchElectionsProvider
from worldincontext.providers.french_parties import CANDIDATES, LISTS, label, label_code, party

NUMBERS = pa.schema(
    [
        *((name, pa.string()) for name in ("id_election", "code_departement", "code_commune")),
        ("libelle_commune", pa.string()),
        *((name, pa.int32()) for name in ("inscrits", "votants", "blancs", "nuls", "exprimes")),
    ]
)
CHOICES = pa.schema(
    [
        *((name, pa.string()) for name in ("id_election", "code_departement", "code_commune")),
        ("nuance", pa.string()),
        ("nom", pa.string()),
        ("no_panneau", pa.int32()),
        ("liste", pa.string()),
        ("libelle_abrege_liste", pa.string()),
        ("nom_tete_liste", pa.string()),
        ("voix", pa.int32()),
    ]
)


def table(schema, rows):
    columns = zip(*rows, strict=True)
    return pa.table(
        [pa.array(c, f.type) for c, f in zip(columns, schema, strict=True)], schema=schema
    )


@pytest.fixture
def read(tmp_path, monkeypatch):
    """Reads these rows with the provider of some kinds of elections."""

    def read(kinds, numbers, votes):
        files = {
            "general_results.parquet": table(NUMBERS, numbers),
            "candidats_results.parquet": table(CHOICES, votes),
        }
        listed = {"resources": [{"url": f"https://example.org/{name}"} for name in files]}
        monkeypatch.setattr(french_elections, "download_text", lambda url: json.dumps(listed))

        def tables_of(url, kept, columns):
            rows = files[url.rpartition("/")[2]]
            rows = rows.filter(kept(rows)).select(columns)
            yield rows.slice(0, 1)  # As if the file had two parts.
            yield rows.slice(1)

        monkeypatch.setattr(french_elections, "tables_of", tables_of)
        provider = FrenchElectionsProvider(*kinds)
        provider.fetch(SimpleNamespace(url="https://example.org"), tmp_path / "file")
        return list(provider.read(tmp_path / "file"))

    return read


def vote(election, department, town, votes, *, label=None, name=None, number=None, listed=None):
    return (election, department, town, label, name, number, listed, None, None, votes)


def results(records):
    return {one.place: one for one in records if isinstance(one, ResultRecord)}


def test_the_polling_stations_are_added_up_at_every_level(read):
    key = "2022_pres_t2"
    records = read(
        ["pres"],
        [
            (key, "01", "01004", "Ambérieu", 100, 80, 5, 5, 70),
            (key, "01", "01004", "Ambérieu", 50, 40, 0, 1, 39),
            (key, "ZA", "97101", "Les Abymes", 10, 5, 0, 0, 5),
            (key, "ZN", "98801", "Belep", 20, 10, 0, 0, 10),
            (key, "ZX", "97701", "Saint-Barthélemy", 8, 4, 0, 0, 4),
            (key, "ZX", "97801", "Saint-Martin", 9, 3, 0, 0, 3),
            (key, "ZZ", "ZZ001", "Abidjan", 30, 12, 0, 0, 12),
            ("2020_muni_t1", "01", "01004", "Ambérieu", 1, 1, 0, 0, 1),
        ],
        [
            vote(key, "01", "01004", 40, name="MACRON"),
            vote(key, "01", "01004", 30, name="LE PEN"),
            vote(key, "01", "01004", 39, name="LE PEN"),
            vote(key, "971", "97101", 5, name="LE PEN"),  # Another code for ZA.
            vote(key, "ZN", "98801", 10, name="MACRON"),
            vote(key, "ZX", "97701", 4, name="MACRON"),
            vote(key, "ZX", "97801", 3, name="MACRON"),
            vote(key, "ZZ", "ZZ001", 12, name="MACRON"),
        ],
    )
    (election,) = [one for one in records if isinstance(one, ElectionRecord)]
    assert (election.code, election.round) == ("fr-president-2022-2", 2)
    assert str(election.held_on) == "2022-04-24"
    assert election.note == ""
    assert [(one.name, one.affiliation.name) for one in election.choices] == [
        ("Marine Le Pen", "Rassemblement national"),
        ("Emmanuel Macron", "La République en marche"),
    ]
    found = results(records)
    # Neither the towns of the collectivities nor those of other countries have outlines.
    assert set(found) == {"01004", "97101", "FRA", "01", "971", "NCL", "BLM", "MAF"}
    assert found["01004"].votes == {"LE PEN": 69, "MACRON": 40}
    assert (found["01"].registered, found["01"].blank, found["01"].spoiled) == (150, 5, 6)
    assert found["FRA"].votes == {"LE PEN": 74, "MACRON": 69}
    assert found["FRA"].voters == 154


def test_blank_votes_are_not_zero_when_they_are_counted_with_the_spoiled_ones(read):
    key = "2007_pres_t1"
    records = read(
        ["pres"],
        [
            (key, "01", "01004", "Ambérieu", 100, 80, None, 10, 70),
            (key, "01", "01005", "Fausse", 10, 11, None, 0, 11),
        ],
        [
            vote(key, "01", "01004", 70, name="BOVÉ"),
            vote(key, "01", "01004", None, name="BOVÉ"),
            vote(key, "01", "01005", 11, name="BOVÉ"),
        ],
    )
    found = results(records)
    assert found["01004"].votes == {"BOVE": 70}  # Nothing in one of its polling stations.
    assert (found["01"].blank, found["01"].spoiled, found["01"].expressed) == (None, None, 81)
    assert "outre-mer" in records[0].note
    assert records[0].choices[0].name == "José Bové"
    # Its votes are only left out at its own level.
    assert "01005" not in found
    assert [one.key for one in records if isinstance(one, Rejection)] == [
        "fr-president-2007-1/01005"
    ]


def test_the_same_label_has_one_code_in_every_election(read):
    first, last = "2004_regi_t1", "2021_regi_t2"
    records = read(
        ["regi"],
        [
            (first, "01", "01004", "Ambérieu", 100, 80, None, 0, 80),
            (last, "01", "01004", "Ambérieu", 100, 80, 0, 0, 80),
        ],
        [
            vote(first, "01", "01004", 50, label="LXG", name="A"),
            vote(first, "01", "01004", 30, label="LDD", name="B"),
            vote(last, "01", "01004", 80, label="LXYZ", name="C"),
        ],
    )
    old, new = (one for one in records if isinstance(one, ElectionRecord))
    assert [(one.code, one.name) for one in old.choices] == [
        ("DVD", "Divers droite"),
        ("EXG", "Extrême gauche"),
    ]
    assert "second tour" not in old.note
    assert "second tour" in new.note
    # A label that is not known yet still has its votes.
    assert (new.choices[0].name, new.choices[0].affiliation.color) == ("XYZ", "")


def test_the_lists_of_the_whole_country_have_their_own_names(read):
    key = "2019_euro_t1"
    votes = [
        (key, "01", "01004", None, None, 23, "PRENEZ LE POUVOIR", None, "BARDELLA Jordan", 50),
        (key, "01", "01004", None, None, 2, "UNE FRANCE ROYALE", None, "DE PREVOISIN Robert", 1),
    ]
    records = read(["euro"], [(key, "01", "01004", "Ambérieu", 100, 51, 0, 0, 51)], votes)
    assert records[0].round is None
    assert [(one.code, one.name) for one in records[0].choices] == [
        ("2", "UNE FRANCE ROYALE (Robert De Prevoisin)"),
        ("23", "Prenez le pouvoir (Jordan Bardella)"),
    ]


def test_an_election_without_a_known_day_is_set_aside(read):
    key = "2051_legi_t1"
    records = read(
        ["legi"],
        [(key, "01", "01004", "Ambérieu", 100, 80, 0, 0, 80)],
        [vote(key, "01", "01004", 80, label="RN")],
    )
    assert [type(one) for one in records] == [Rejection]


def test_every_party_that_is_named_exists():
    for named in (*CANDIDATES.values(), *LISTS.values()):
        for name, group in named.values():
            assert name
            assert group is None or party(group).color
    assert label(label_code("BC-RN", is_list=False)).name == "Rassemblement national"
    assert label_code("LDVD", is_list=True) == "DVD"
