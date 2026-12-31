import csv
from collections import defaultdict
from decimal import Decimal

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.territories import ISO

_DEPARTMENT = "insee-departement"
_REGION = "insee-region"
_CENTS = Decimal("0.01")
_ADDED_UP = ", somme des départements"


class RecordedCrimeProvider(DataProvider):
    """The crimes recorded by the police and gendarmerie of France since 2016, where they happened.

    From the statistical service of the ministry of the Interior (SSMSI). The file gives a number
    by department. The regions, or the whole country, are the sum of their departments: only for
    kinds counted by victim or by fact, never by offender, who can act in several departments.
    """

    name = "ssmsi_recorded_crime"
    display_name = "SSMSI, crimes et délits enregistrés"
    site_url = (
        "https://www.data.gouv.fr/datasets/bases-statistiques-communale-departementale-et-"
        "regionale-de-la-delinquance-enregistree-par-la-police-et-la-gendarmerie-nationales"
    )
    documentation_url = site_url
    publisher = "Ministère de l'Intérieur (SSMSI)"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = "https://www.data.gouv.fr/api/1/datasets/r/2b27a675-e3bf-41ef-a852-5fb9ab483967"
    citation = (
        "SSMSI, Base statistique départementale de la délinquance enregistrée par la police et la "
        "gendarmerie nationales"
    )

    def __init__(self, *kinds, counted, whole_country=False):
        """Add up the ``kinds`` of the file, all counted in the same unit."""
        super().__init__()
        self.kinds = kinds
        self.counted = counted
        self.whole_country = whole_country

    def read(self, path):
        numbers, residents = defaultdict(int), {}
        found = set()
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file, delimiter=";"):
                if row["indicateur"] not in self.kinds:
                    continue
                area = row["Code_region"], row["Code_departement"], row["annee"]
                try:
                    numbers[area] += int(row["nombre"])
                    residents[area] = int(row["insee_pop"])
                except ValueError as error:
                    yield Rejection("/".join(area), f"Unreadable figure: {error!r}")
                    return
                found.add(row["indicateur"])
        if missing := set(self.kinds) - found:
            yield Rejection("kinds", f"The source no longer has: {', '.join(sorted(missing))}.")
            return
        yield from self._rates(numbers, residents)

    def _rates(self, numbers, residents):
        crimes, people, members = defaultdict(int), defaultdict(int), defaultdict(int)
        for area, number in numbers.items():
            region, department, year = area
            if self.whole_country:
                places = [(ISO, "FRA")]
            else:
                places = [(_DEPARTMENT, department), (_REGION, region)]
            for place in places:
                crimes[*place, year] += number
                people[*place, year] += residents[area]
                members[*place, year] += 1
        for (scheme, code, year), number in crimes.items():
            key = scheme, code, year
            yield FigureRecord(
                key="/".join(key),
                country=code,
                scheme=scheme,
                label="France" if scheme == ISO else code,
                valid=TemporalRange.whole_year(int(year)),
                value=(Decimal(number) * 100_000 / people[key]).quantize(_CENTS),
                population=self.counted + (_ADDED_UP if members[key] > 1 else ""),
            )
