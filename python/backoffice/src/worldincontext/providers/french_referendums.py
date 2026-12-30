import io
import zipfile
from dataclasses import dataclass
from datetime import date

import xlrd
from data_bridge import DataProvider, Rejection
from django_elections.loading import ChoiceFact

from worldincontext.politics.elections.records import ElectionRecord, ResultRecord, add_up
from worldincontext.society.population.records import ISO

from .files import download_all
from .french_places import ABROAD, COMMUNE, commune, department, is_department, place_of

_FILES = "https://static.data.gouv.fr/resources"
_CHOICES = (ChoiceFact(code="yes", name="Oui"), ChoiceFact(code="no", name="Non"))
_ANSWERS = {"yes": "oui", "no": "non"}


@dataclass(frozen=True)
class _Referendum:
    held_on: date
    name: str
    question: str
    #: Addresses of the workbooks. The same one can have every level.
    departments: str
    communes: str
    code: str = ""
    place: str = "FRA"
    scheme: str = ISO


_REFERENDUMS = (
    _Referendum(
        held_on=date(1992, 9, 20),
        name="Référendum de 1992 sur le traité de Maastricht",
        question=(
            "Approuvez-vous le projet de loi soumis au peuple français par le Président de la "
            "République autorisant la ratification du traité sur l'Union européenne ?"
        ),
        departments=(
            "referendum-de-1992-571465/3dbc3cfa-19db-4742-a68b-c09d39c955a0/20140507-044740/"
            "cab108ed297b9c87bd77b76db521b30e226d46d36579ee5e709751aba37846.xls"
        ),
        communes=(
            "referendum-de-1992-571467/6684d3db-26c0-4e6b-838a-209fa61266ec/20140507-044740/"
            "b4aad8b8f738ebb48fa31ca00825c452244406ee8ae53831ef398e554852ca.xls"
        ),
    ),
    _Referendum(
        held_on=date(2000, 9, 24),
        name="Référendum de 2000 sur le quinquennat",
        question=(
            "Approuvez-vous le projet de loi constitutionnelle fixant la durée du mandat du "
            "Président de la République à cinq ans ?"
        ),
        departments=(
            "referendum-de-2000-571469/ad1a24ac-2b07-4c6f-aa66-2f2888b6fb4f/20140507-044741/"
            "9517fe9620351baa5c57e47df23590207a2f62dca8e6ba7d26bbda8451e865.xls"
        ),
        communes=(
            "referendum-de-2000-571471/9000b6df-fd27-4f35-ab7b-ed68dd369bdc/20140507-044741/"
            "cb1d4a0de751265c0d429d71b83d35c0313b415095668ef7e3ba0c18d611c0.xls"
        ),
    ),
    _Referendum(
        held_on=date(2005, 5, 29),
        name="Référendum de 2005 sur la Constitution européenne",
        question=(
            "Approuvez-vous le projet de loi qui autorise la ratification du traité établissant "
            "une Constitution pour l'Europe ?"
        ),
        departments=(
            "referendum-de-2005-571473/f5837f15-2891-4951-a36e-46211c87646f/20140507-044742/"
            "cd65a14d56f53f704af4922d75223773ca39b5f92ceecd7d69a07ed1e19c53.xls"
        ),
        communes=(
            "referendum-de-2005-571475/77de94f3-7705-4ac3-9e8c-1749ae11fa06/20140507-044742/"
            "225784b919dc4714c5b89cc4ea658805568558c55efc2fc83132a08bbfd8ca.xls"
        ),
    ),
    _Referendum(
        held_on=date(2013, 4, 7),
        name="Référendum de 2013 en Alsace sur la collectivité unique",
        question=(
            "Approuvez-vous le projet de création, en Alsace, d'une Collectivité territoriale "
            "d'Alsace, par fusion du Conseil régional d'Alsace, du Conseil général du Bas-Rhin "
            "et du Conseil général du Haut-Rhin ?"
        ),
        departments=(
            alsace := "referendum-du-7-avril-2013-alsace-resultats-572264/"
            "e79edcd2-e863-4517-9ceb-1085e2d249f8/20140507-044742/"
            "cb5f907d61ecd1036720dd4be906ddb46431e90a88e3259b145759eb0bfdec.xls"
        ),
        communes=alsace,
        code="fr-alsace-referendum-2013",
        place="42",
        scheme="insee-region",
    ),
)


class FrenchReferendumsProvider(DataProvider):
    """The referendums of France since 1992, down to the municipalities.

    The ministry published one or two workbooks for each. No other national one was held since.
    """

    name = "french_referendums"
    display_name = "Ministère de l'Intérieur, résultats des référendums"
    site_url = "https://www.data.gouv.fr/datasets/referendum-de-2005-571473"
    documentation_url = site_url
    publisher = "Ministère de l'Intérieur"
    license = "Licence Ouverte 1.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_version = "2014-05-07"
    dataset_url = _FILES
    citation = "Ministère de l'Intérieur, résultats des référendums de 1992, 2000, 2005 et 2013"

    def fetch(self, dataset, path):
        files = dict.fromkeys(
            file for one in _REFERENDUMS for file in (one.departments, one.communes)
        )
        return download_all({name: f"{dataset.url}/{name}" for name in files}, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for one in _REFERENDUMS:
                yield from _read(one, archive)


def _read(referendum, archive):
    code = referendum.code or f"fr-referendum-{referendum.held_on.year}"
    yield ElectionRecord(
        code=code,
        kind="referendum",
        name=referendum.name,
        question=referendum.question,
        held_on=referendum.held_on,
        choices=_CHOICES,
        place=referendum.place,
        scheme=referendum.scheme,
    )
    results = {}
    for key, _, label, numbers in _rows(archive, referendum.departments, "département"):
        results[key] = ResultRecord(election=code, place=key, scheme="", label=label, **numbers)
    yield ResultRecord(
        election=code,
        place=referendum.place,
        scheme=referendum.scheme,
        label=referendum.name,
        **add_up(results.values()),
    )
    for key, result in results.items():
        if key != ABROAD:
            place, scheme = place_of(key)
            yield ResultRecord(**vars(result) | {"place": place, "scheme": scheme})
    for key, number, label, numbers in _rows(archive, referendum.communes, "commune"):
        if not is_department(key):
            continue
        place = commune(key, number)
        if numbers["voters"] > numbers["registered"]:
            yield Rejection(f"{code}/{place}", f"More voters than registered in {label}.")
            continue
        yield ResultRecord(election=code, place=place, scheme=COMMUNE, label=label, **numbers)


def _rows(archive, file, level):
    """Department, number, name and numbers of each place of the sheet of this level."""
    book = xlrd.open_workbook(
        file_contents=archive.read(file), logfile=io.StringIO(), on_demand=True
    )
    sheet = _sheet(book, level)
    rows = [sheet.row_values(row) for row in range(sheet.nrows)]
    start = next(n for n, row in enumerate(rows) if "Inscrits" in row)
    header = [str(cell).strip().lower() for cell in rows[start]]
    columns = {
        name: header.index(title)
        for name, title in (
            ("registered", "inscrits"),
            ("voters", "votants"),
            ("expressed", "exprimés"),
        )
    }
    first = [str(cell).strip().lower() for cell in rows[start + 1]]
    # The votes are under the answer, or after it on each row.
    answers = {
        choice: first.index(answer) + 1 if answer in first else header.index(answer)
        for choice, answer in _ANSWERS.items()
    }
    number = next((n for n, title in enumerate(header) if title.startswith("code") and n), 0)
    name = columns["registered"] - 1
    for row in rows[start + 1 :]:
        if row[0] == "":
            continue
        yield (
            department(_text(row[0])),
            _text(row[number]),
            str(row[name]).strip(),
            {
                **{key: int(row[column]) for key, column in columns.items()},
                "votes": {choice: int(row[column]) for choice, column in answers.items()},
            },
        )


def _sheet(book, level):
    if book.sheet_names()[0] == "Feuil1":
        return book.sheet_by_index(0)
    plain = level.replace("é", "e")
    names = (n for n in book.sheet_names() if n.lower().replace("é", "e").startswith(plain))
    return book.sheet_by_name(next(names))


def _text(cell):
    return str(int(cell)) if isinstance(cell, float) else cell
