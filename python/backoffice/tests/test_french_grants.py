"""What the French State gives to associations, from small files with the form of the real ones."""

import io
import json
import zipfile

import openpyxl
from data_bridge import Fact

from worldincontext.providers import french_grants
from worldincontext.providers.french_grants import FrenchGrantsProvider

OLD = (
    "\ufeffprogramme_2016;siren;nic;denomination;montant;objet;cog_code_departement;"
    "cog_code_commune;nomenclature_juridique\n"
    "147;482078078;00011;ASS DK-BEL.;12500.0;Danse;1;053;9220\n"
    "147;;;SANS NUMERO;10.5;;99;109;9220\n"
    "147;123456789;00011;MARTIN Jeanne;900.0;;75;056;1000\n"
)
WINDOWS = (
    "Programme;SIREN;NIC;Dénomination;Montant;Objet 2020;Catégorie juridique;COG : code\r\n"
    "101;301294831;88;APSIS;     1 190,00;médiation;9220;69387\r\n"
    "101;301294831;88;APSIS;     1 190,00;médiation;9220;69387\r\n"
    "999;301294831;88;APSIS;-5,00;rendu;9220;69387\r\n"
    "999;301294831;88;APSIS;?;illisible;9220;69387\r\n"
).encode("cp1252")


def workbook(*rows):
    book, content = openpyxl.Workbook(), io.BytesIO()
    for row in rows:
        book.active.append(row)
    book.save(content)
    return content.getvalue()


def test_each_year_has_its_own_form(tmp_path, monkeypatch):
    lists = {
        "2016.csv": OLD,
        "2019.xlsx": workbook(
            ["Crédits attribués au monde associatif en 2019"],
            ["Programme", "SIREN", "NIC", "Dénomination", "Montant", "Objet 2019"]
            + ["Catégorie juridique", "COG : code"],
            [
                101,
                1294831,
                88,
                "APSIS\xa0EMERGENCE",
                "\xa0\xa03\xa0300,00",
                "un\xa0lieu",
                9220,
                1004,
            ],
        ),
        "2020.csv": WINDOWS,
    }
    monkeypatch.setattr(french_grants, "_LISTS", dict.fromkeys(lists))
    names = {
        "programs-2025.json": json.dumps([{"code": "147", "name": "Politique de la ville"}]),
        "programs-2014.json": json.dumps(
            [{"code": 101, "name": "Accès au droit"}, {"code": 147, "name": "Ancien nom"}]
        ),
    }
    with zipfile.ZipFile(tmp_path / "x", "w") as archive:
        for name, content in {**names, **lists}.items():
            archive.writestr(name, content)
    records = list(FrenchGrantsProvider().read(tmp_path / "x"))
    grants = [record.payload for record in records if isinstance(record, Fact)]
    assert [
        (g.valid.start.earliest.year, g.title, str(g.amounts[0].value), g.program) for g in grants
    ] == [
        (2016, "ASS DK-BEL. : Danse", "12500.00", "147 · Politique de la ville"),
        (2016, "SANS NUMERO", "10.50", "147 · Politique de la ville"),
        (2019, "APSIS EMERGENCE : un lieu", "3300.00", "101 · Accès au droit"),
        (2020, "APSIS : médiation", "1190.00", "101 · Accès au droit"),
        (2020, "APSIS : médiation", "1190.00", "101 · Accès au droit"),
    ]
    # A district is in its city, and a foreign country has no municipality.
    assert [g.place and g.place.code for g in grants] == ["01053", None, "01004", "69123", "69123"]
    assert [g.contractors[0].code for g in grants[:3]] == ["482078078", "", "001294831"]
    # The same line twice is two payments.
    assert len({record.key for record in records}) == len(records)
    others = {record.key: record.reason for record in records if not isinstance(record, Fact)}
    assert "MARTIN" not in str(others)
    assert others["2016/form/1000"].startswith("1 payments")
    assert len(others) == 3
