import hashlib
import json
import tempfile
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from data_bridge import DataProvider, DownloadError, Rejection
from django_elections.loading import ChoiceFact

from worldincontext.politics.elections.records import ElectionRecord, ResultRecord, add_up

from .files import download_text
from .french_parties import CANDIDATES, LISTS, label, label_code, party
from .french_places import ABROAD, COMMUNE, department, is_department, place_of
from .remote import tables_of

_NUMBERS, _VOTES, _NAMES = "numbers.parquet", "votes.parquet", "names.json"
_PLACE = ["id_election", "code_departement", "code_commune"]
_COLUMNS = {
    "registered": "inscrits",
    "voters": "votants",
    "blank": "blancs",
    "spoiled": "nuls",
    "expressed": "exprimes",
}
_CHOICE = ["nuance", "nom", "no_panneau", "liste", "libelle_abrege_liste", "nom_tete_liste"]

_BY_LABEL = (
    "Les voix sont réunies par nuance : l'étiquette que le ministère donne à chaque candidat ou "
    "liste, qui peut la contester."
)
_RUNOFF = "Il n'y a pas de second tour là où tout a été décidé au premier."
_HALF = "Seule la moitié des cantons votait, et Paris n'en a pas."
_DEPARTMENTS = (
    "Pas de vote à Paris ni dans les collectivités qui remplacent un département, comme la "
    "métropole de Lyon."
)

#: By code of the source: kind, name, and what a reader must know.
_KINDS = {
    "pres": ("president", "Élection présidentielle", ""),
    "euro": ("european", "Élections européennes", ""),
    "legi": ("parliament", "Élections législatives", _BY_LABEL),
    "regi": ("regional", "Élections régionales", _BY_LABEL),
    "cant": ("local", "Élections cantonales", f"{_BY_LABEL} {_HALF}"),
    "dpmt": ("local", "Élections départementales", f"{_BY_LABEL} {_DEPARTMENTS}"),
}
_INCOMPLETE = (
    "La source n'a pas les collectivités d'outre-mer, ni les Français de l'étranger : les totaux "
    "du pays sont un peu plus bas que les résultats proclamés."
)
_WITHOUT_RUNOFF = {"legi", "regi", "cant", "dpmt"}

#: The source does not say when an election was held.
_DAYS = {
    "1999_euro": [date(1999, 6, 13)],
    "2001_cant": [date(2001, 3, 11), date(2001, 3, 18)],
    "2002_pres": [date(2002, 4, 21), date(2002, 5, 5)],
    "2002_legi": [date(2002, 6, 9), date(2002, 6, 16)],
    "2004_cant": [date(2004, 3, 21), date(2004, 3, 28)],
    "2004_regi": [date(2004, 3, 21), date(2004, 3, 28)],
    "2004_euro": [date(2004, 6, 13)],
    "2007_pres": [date(2007, 4, 22), date(2007, 5, 6)],
    "2007_legi": [date(2007, 6, 10), date(2007, 6, 17)],
    "2008_cant": [date(2008, 3, 9), date(2008, 3, 16)],
    "2009_euro": [date(2009, 6, 7)],
    "2010_regi": [date(2010, 3, 14), date(2010, 3, 21)],
    "2011_cant": [date(2011, 3, 20), date(2011, 3, 27)],
    "2012_pres": [date(2012, 4, 22), date(2012, 5, 6)],
    "2012_legi": [date(2012, 6, 10), date(2012, 6, 17)],
    "2014_euro": [date(2014, 5, 25)],
    "2015_dpmt": [date(2015, 3, 22), date(2015, 3, 29)],
    "2015_regi": [date(2015, 12, 6), date(2015, 12, 13)],
    "2017_pres": [date(2017, 4, 23), date(2017, 5, 7)],
    "2017_legi": [date(2017, 6, 11), date(2017, 6, 18)],
    "2019_euro": [date(2019, 5, 26)],
    "2021_dpmt": [date(2021, 6, 20), date(2021, 6, 27)],
    "2021_regi": [date(2021, 6, 20), date(2021, 6, 27)],
    "2022_pres": [date(2022, 4, 10), date(2022, 4, 24)],
    "2022_legi": [date(2022, 6, 12), date(2022, 6, 19)],
    "2024_euro": [date(2024, 6, 9)],
    "2024_legi": [date(2024, 6, 30), date(2024, 7, 7)],
}


class FrenchElectionsProvider(DataProvider):
    """The elections of France since 1999, from the files of the ministry put together.

    Only the kinds of elections in ``kinds`` are read. The source has the results of each polling
    station: they are added up by municipality as soon as they are read.

    The municipal elections are left out: each municipality has its own lists.
    """

    site_url = "https://www.data.gouv.fr/datasets/donnees-des-elections-agregees"
    documentation_url = site_url
    publisher = "Ministère de l'Intérieur, données réunies par data.gouv.fr"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_version = "latest"
    dataset_url = "https://www.data.gouv.fr/api/1/datasets/donnees-des-elections-agregees/"
    citation = "Ministère de l'Intérieur, résultats des élections, réunis par data.gouv.fr"

    def __init__(self, *kinds):
        self.kinds = kinds
        self.name = f"french_elections_{'_'.join(kinds)}"
        self.display_name = f"Ministère de l'Intérieur, {', '.join(_KINDS[k][1] for k in kinds)}"

    def fetch(self, dataset, path):
        resources = json.loads(download_text(dataset.url))["resources"]
        pattern = f"^[0-9]{{4}}_({'|'.join(self.kinds)})_t[12]$"

        def tables(file, columns):
            url = next((r["url"] for r in resources if r["url"].endswith(f"/{file}")), None)
            if not url:
                raise DownloadError(f"{dataset.url}: no file named {file}.")
            return tables_of(
                url,
                lambda rows: pc.match_substring_regex(rows["id_election"], pattern),
                columns,
            )

        names = [*_COLUMNS.values()]
        numbers = _summed(
            tables("general_results.parquet", [*_PLACE, "libelle_commune", *names]),
            _PLACE,
            names,
            also=["libelle_commune"],
        )
        choices = defaultdict(dict)
        votes = _summed(
            (
                _with_choices(table, choices)
                for table in tables("candidats_results.parquet", [*_PLACE, *_CHOICE, "voix"])
            ),
            [*_PLACE, "choice"],
            ["voix"],
            skip_nulls=True,  # Of a candidate who got no vote in a polling station.
        )
        # ZipInfo has a fixed date, so the same content always gives the same SHA-256.
        with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(path, "w") as archive:
            for name, table in ((_NUMBERS, numbers), (_VOTES, votes)):
                file = Path(folder) / name
                pq.write_table(table, file, compression="zstd")
                archive.writestr(zipfile.ZipInfo(name), file.read_bytes())
            text = json.dumps(choices, ensure_ascii=False, sort_keys=True)
            archive.writestr(zipfile.ZipInfo(_NAMES), text)
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            choices = json.loads(archive.read(_NAMES))
            with archive.open(_NUMBERS) as file:
                numbers = pq.read_table(file)
            with archive.open(_VOTES) as file:
                votes = pq.read_table(file)
        for election in sorted(choices):
            key, _, number = election.rpartition("_t")
            if len(_DAYS.get(key, [])) < int(number):
                yield Rejection(election, "The day of this election is not known: add it.")
                continue
            yield from _read(
                key,
                int(number),
                choices[election],
                numbers.filter(pc.equal(numbers["id_election"], election)).to_pylist(),
                votes.filter(pc.equal(votes["id_election"], election)).to_pylist(),
            )


def _summed(tables, keys, numbers, also=(), skip_nulls=False):
    """The rows of all the tables, added up by ``keys``.

    A sum with a missing number is missing too, or with ``skip_nulls`` only if all of them are.
    """
    options = pc.ScalarAggregateOptions(skip_nulls=skip_nulls)
    aggregates = [(name, "sum", options) for name in numbers]
    aggregates += [(name, "min", None) for name in also]
    columns = [*keys, *numbers, *also]

    def add(table):
        return table.group_by(keys).aggregate(aggregates).select(_named(aggregates, keys))

    parts = [add(table).rename_columns(columns) for table in tables]
    total = add(pa.concat_tables(parts)).rename_columns(columns)
    return total.sort_by([(key, "ascending") for key in keys])


def _named(aggregates, keys):
    return [*keys, *(f"{name}_{function}" for name, function, _ in aggregates)]


def _with_choices(votes, names):
    """The votes by code of choice. ``names`` receives what the source calls each, by election."""
    keys = ["id_election", *_CHOICE]
    for name in _CHOICE:  # A join never matches a null.
        column = votes[name]
        nothing = -1 if pa.types.is_integer(column.type) else ""
        votes = votes.set_column(
            votes.schema.get_field_index(name), name, pc.fill_null(column, nothing)
        )
    codes = []
    known = votes.group_by(keys).aggregate([]).sort_by([(key, "ascending") for key in keys])
    for row in known.to_pylist():
        code, name = _choice(row)
        if code:
            names[row["id_election"]].setdefault(code, name)
        codes.append(code)
    known = known.append_column("choice", pa.array(codes, pa.string()))
    votes = votes.join(known, keys=keys).select([*_PLACE, "choice", "voix"])
    return votes.filter(pc.is_valid(votes["choice"]))


def _choice(row):
    """Code and name of what a row is about. No code if the source does not say."""
    year, kind, _ = row["id_election"].split("_")
    if kind == "pres":
        return _plain(row["nom"]), row["nom"]
    if kind == "euro" and int(year) in LISTS:
        name = row["liste"] or row["libelle_abrege_liste"]
        if name and row["nom_tete_liste"]:
            name = f"{name} ({_head(row['nom_tete_liste'])})"
        return str(row["no_panneau"]), name or f"Liste {row['nom'].title()}"
    if not row["nuance"]:
        return None, ""
    return label_code(row["nuance"], is_list=kind in ("euro", "regi")), ""


def _plain(name):
    """``de VILLIERS`` or ``BOVÉ`` as DE VILLIERS and BOVE."""
    letters = unicodedata.normalize("NFD", name.upper())
    return "".join(letter for letter in letters if not unicodedata.combining(letter))


def _head(name):
    """``DE PREVOISIN Robert`` as Robert De Prevoisin."""
    words = name.split()
    surname = [word for word in words if word.isupper()]
    return " ".join([*(word for word in words if word not in surname), *surname]).title()


def _read(key, number, names, numbers, votes):
    year, kind = key.split("_")
    title, name, note = _KINDS[kind]
    code = f"fr-{title}-{year}-{number}"
    if kind == "euro" and int(year) not in LISTS:
        note = f"{_BY_LABEL} Chaque grande région avait ses propres listes."
    if number == 2 and kind in _WITHOUT_RUNOFF:
        note = f"{note} {_RUNOFF}"
    if kind in ("pres", "legi", "euro") and not any(
        department(row["code_departement"]) == "988" for row in numbers
    ):
        note = f"{note} {_INCOMPLETE}".strip()
    yield ElectionRecord(
        code=code,
        kind=title,
        name=f"{name} de {year}{' en France' if kind == 'euro' else ''}",
        round=None if len(_DAYS[key]) == 1 else number,
        held_on=_DAYS[key][number - 1],
        choices=tuple(_fact(kind, int(year), one, names[one]) for one in sorted(names)),
        note=note,
        place="FRA",
    )
    # The two files do not always write the code of an overseas department in the same way: ZA or
    # 971. That of a municipality is enough.
    received = defaultdict(Counter)
    for row in votes:
        if row["voix"] is not None:
            received[row["code_commune"]][row["choice"]] += row["voix"]
    places = defaultdict(list)
    for row in numbers:
        place = department(row["code_departement"])
        town = row["code_commune"]
        values = {name: row[column] for name, column in _COLUMNS.items()}
        if values["blank"] is None:  # The spoiled votes then include them.
            values["spoiled"] = None
        result = ResultRecord(
            election=code,
            place=town,
            scheme=COMMUNE,
            label=row["libelle_commune"] or town,
            votes=dict(received[town]),
            **values,
        )
        # Two collectivities can share the code of a department.
        island = _ISLANDS.get(town[:3])
        places[island or place].append(result)
        if island or not is_department(place):
            continue
        if (values["voters"] or 0) > (values["registered"] or 0):
            yield Rejection(f"{code}/{town}", f"More voters than registered in {result.label}.")
            continue
        yield result
    yield _sum(code, "FRA", "iso-3166-1-alpha-3", [one for all in places.values() for one in all])
    for place, results in places.items():
        if place in _ISLANDS.values():
            yield _sum(code, place, "iso-3166-1-alpha-3", results)
        elif place != ABROAD:
            yield _sum(code, *place_of(place), results)


#: Saint-Barthélemy and Saint-Martin, by the start of the code of their only municipality.
_ISLANDS = {"977": "BLM", "978": "MAF"}


def _sum(election, place, scheme, results):
    return ResultRecord(
        election=election, place=place, scheme=scheme, label=place, **add_up(results)
    )


def _fact(kind, year, code, name):
    if kind == "pres":
        name, group = CANDIDATES.get(year, {}).get(code, (name.title(), None))
        return ChoiceFact(code=code, name=name, affiliation=party(group))
    if kind == "euro" and year in LISTS:
        name, group = LISTS[year].get(int(code), (name, None))
        return ChoiceFact(code=code, name=name[:300], affiliation=party(group))
    found = label(code)
    return ChoiceFact(code=code, name=found.name, affiliation=found)
