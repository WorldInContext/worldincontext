import io
import json
import zipfile
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from data_bridge import DownloadError, Rejection
from django.core.management import call_command
from django_public_works.models import Work

from worldincontext.providers import decp, remote, sirene
from worldincontext.providers.decp import DecpProvider, DecpPurchasesProvider

COMPANY, UNNAMED, PERSON, HIDDEN = "111111111", "222222222", "333333333", "444444444"
TYPES = {
    "montant": pa.float64(),
    "dureeMois": pa.int32(),
    "dateNotification": pa.date32(),
    "datePublicationDonnees": pa.date32(),
    "modification_id": pa.int32(),
}
SCHEMA = pa.schema([(name, TYPES.get(name, pa.string())) for name in decp._COLUMNS])


def row(uid="a", **changes):
    return {
        "uid": uid,
        "id": "2025-01",
        "nature": "Marché",
        "techniques": "Sans objet",
        "objet": "Création d'un  giratoire",
        "codeCPV": "45233128",
        "montant": 271336.5,
        "montant_anomalie": None,
        "dureeMois": 4,
        "dateNotification": date(2025, 1, 30),
        "datePublicationDonnees": date(2025, 2, 3),
        "lieuExecution_code": "25370",
        "lieuExecution_typeCode": "Code postal",
        "acheteur_id": "21250318900011",
        "acheteur_nom": "Commune de Jougne",
        "acheteur_categorie": "Commune",
        "acheteur_commune_code": "25318",
        "titulaire_id": f"{COMPANY}00011",
        "titulaire_nom": "Routes du Doubs",
        "modification_id": 0,
    } | changes


@pytest.fixture
def read(tmp_path, monkeypatch, settings):
    """Import small files with the form of the real ones: no test uses the network."""
    settings.MEDIA_ROOT = tmp_path / "media"
    source, units = tmp_path / "decp.parquet", tmp_path / "units.parquet"
    forms = ((COMPANY, 5710, "O"), (UNNAMED, 5499, "O"), (PERSON, 1000, "O"), (HIDDEN, 5499, "P"))
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "siren": siren,
                    "denominationUniteLegale": f"NOM {siren}",
                    "categorieJuridiqueUniteLegale": form,
                    "statutDiffusionUniteLegale": status,
                }
                for siren, form, status in forms
            ]
        ),
        units,
    )
    resources = [{"title": "schema.json", "url": "no"}, {"title": decp._FILE, "url": str(source)}]
    towns = [
        ["25318", "25370", None],
        ["25001", "25370", None],
        ["01001", "01400", None],
        ["75056", None, None],
    ]
    monkeypatch.setattr(decp, "download_text", lambda url: json.dumps({"resources": resources}))
    monkeypatch.setattr(decp, "features_of", lambda *args, **options: towns)
    monkeypatch.setattr(sirene, "_file_urls", lambda url: {"StockUniteLegale": str(units)})
    monkeypatch.setattr(remote, "RemoteFile", lambda path, block: open(path, "rb"))

    def read(*rows, provider=DecpProvider):
        pq.write_table(pa.Table.from_pylist(list(rows), SCHEMA), source, row_group_size=2)
        path = tmp_path / "found.zip"
        provider = provider()
        provider.fetch(provider.describe(), path)
        read.content = path.read_bytes()
        return {item.key: item if isinstance(item, Rejection) else item.payload
                for item in provider.read(path)}  # fmt: skip

    read.resources = resources
    return read


def amounts(work):
    return {amount.kind: str(amount.value) for amount in work.amounts}


def test_a_contract_has_its_amount_its_town_and_its_company(read):
    works = read(row(), row("b", codeCPV="33000000"))
    assert works.keys() == {"a"}
    work = works["a"]
    assert (work.title, work.reference) == ("Création d'un giratoire", "2025-01")
    assert (work.owner_scheme, work.owner_code) == ("siren", "212503189")
    assert (work.category_scheme, work.category_code) == ("cpv", "45233128")
    assert amounts(work) == {"contract": "271336.50"}
    assert work.amounts[0].with_tax is False
    assert (work.place.code, work.place.level) == ("25318", "municipality")
    assert [(c.name, c.scheme, c.code) for c in work.contractors] == [
        ("Routes du Doubs", "siren", COMPANY)
    ]
    assert (work.valid.start.earliest, work.valid.end.earliest) == (
        date(2025, 1, 30),
        date(2025, 5, 30),
    )


def test_a_person_is_never_kept_even_in_the_file(read):
    works = read(
        row(titulaire_id=f"{PERSON}00011", titulaire_nom="Jeanne Dupont"),
        row(titulaire_id=f"{HIDDEN}00011", titulaire_nom="Cachée"),
        row(titulaire_id="FR123", titulaire_nom="Sans numéro"),
        row(titulaire_id=f"{UNNAMED}00011", titulaire_nom=None),
        row(titulaire_id=f"{UNNAMED}00029", titulaire_nom=None),
        row(),
    )
    # The register of Insee gives the name that the contract lacks.
    assert [c.name for c in works["a"].contractors] == ["Routes du Doubs", f"NOM {UNNAMED}"]
    rows = decp._rows(pa.BufferReader(_contracts(read.content)))
    kept = {(row["titulaire_id"], row["titulaire_nom"]) for row in rows}
    assert (None, None) in kept
    assert not [name for siren, name in kept if name and name != "Routes du Doubs"]
    assert not [siren for siren, _ in kept if siren and siren[:9] in (PERSON, HIDDEN)]


def _contracts(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return archive.read(decp._CONTRACTS)


def test_the_last_version_of_a_contract_keeps_its_first_amount_and_date(read):
    later = {"dateNotification": date(2025, 6, 1), "titulaire_id": f"{UNNAMED}00011"}
    works = read(
        row(modification_id=2, montant=300000.0, dureeMois=12, titulaire_nom="Autre", **later),
        row(modification_id=0),
        row(modification_id=1, montant=280000.0),
        row("same", modification_id=0),
        row("same", modification_id=1),
    )
    assert amounts(works["a"]) == {"contract": "271336.50", "contract_revised": "300000.00"}
    assert [c.name for c in works["a"].contractors] == ["Autre"]
    assert works["a"].valid.start.earliest == date(2025, 1, 30)
    assert works["a"].valid.end.earliest == date(2026, 1, 30)
    assert amounts(works["same"]) == {"contract": "271336.50"}


def test_what_the_source_gets_wrong_is_left_out(read):
    works = read(
        row("aberrant", montant=99999999999.99, montant_anomalie="aberrant"),
        row("suspect", montant=5000000.0, montant_anomalie="suspect"),
        row("one", montant=1.0),
        row("none", montant=None, dureeMois=None),
        row("negative", montant=-5.0, dureeMois=9999),
        row("framework", nature="Accord-cadre", techniques=None),
        row("old", dateNotification=date(202, 1, 1)),
        row("undated", dateNotification=None),
        row("untitled", objet=" "),
    )
    for key in ("aberrant", "one", "none", "negative"):
        assert amounts(works[key]) == {}
    assert amounts(works["suspect"]) == {"contract": "5000000.00"}
    assert amounts(works["framework"]) == {"framework_ceiling": "271336.50"}
    for key in ("none", "negative"):
        assert works[key].valid.start.earliest == date(2025, 1, 1)
        assert works[key].valid.end.earliest == date(2026, 1, 1)
    for key in ("old", "undated", "untitled"):
        assert isinstance(works[key], Rejection)


@pytest.mark.parametrize(
    "kind, code, buyer, office, expected",
    [
        ("Code postal", "25370", "Commune", "25318", "25318"),
        ("CODE POSTAL", "25370", "État", "25318", "25"),  # Two towns share it.
        ("Code postal", "01400", "État", "25318", "01001"),
        ("Code postal", "1400", "État", "25318", "01001"),
        ("Code postal", "01400", "Groupement de communes", "01001", "01"),  # Its office.
        ("Code postal", "25030", "Commune", "25318", "25318"),  # A code for its mail.
        ("Code postal", "75011", "État", "75104", "75056"),
        ("Code postal", "20200", "État", "25318", None),
        ("Code postal", "ici", "Commune", "25318", None),
        ("Code commune", "01001", "Commune", "25318", "01001"),
        ("Code commune", "25370", "Commune", "25318", "25318"),  # In fact a postal code.
        ("Code Commune", "75104", "Commune", "75104", "75056"),
        ("Code département", "25", "Commune", "25318", "25318"),
        ("Code département", "1", "Commune", "25318", "01"),
        ("Code département", "25", None, None, "25"),
        ("Code région", "25", "Commune", "25318", None),
        (None, None, "Commune", "25318", None),
    ],
)
def test_a_place_is_as_precise_as_what_the_source_says(read, kind, code, buyer, office, expected):
    changes = {
        "lieuExecution_typeCode": kind,
        "lieuExecution_code": code,
        "acheteur_categorie": buyer,
        "acheteur_commune_code": office,
    }
    place = read(row(**changes))["a"].place
    assert (place and place.code) == expected


@pytest.mark.django_db
def test_the_contracts_are_recorded_once(read):
    read(row())
    call_command("run_pipeline", "decp-works")
    call_command("run_pipeline", "decp-works")
    work = Work.objects.get()
    assert work.contractors == [{"name": "Routes du Doubs", "scheme": "siren", "code": COMPANY}]
    assert work.amounts[0]["kind"] == "contract"


def test_a_source_without_its_file_is_an_error(read):
    read.resources.pop()
    with pytest.raises(DownloadError):
        read(row())


def test_the_other_contracts_are_read_apart_from_a_threshold(read):
    rows = [
        row("works"),
        row("small", codeCPV="55524000", montant=39_999.0),
        row("meals", codeCPV="55524000", montant=30_000.0),
        row("meals", codeCPV="55524000", montant=52_000.0, modification_id=1),
        row("unknown", codeCPV="55524000", montant=None),
    ]
    assert set(read(*rows)) == {"works"}
    (meals,) = read(*rows, provider=DecpPurchasesProvider).values()
    # The first version is kept, even under the threshold.
    assert amounts(meals) == {"contract": "30000.00", "contract_revised": "52000.00"}
