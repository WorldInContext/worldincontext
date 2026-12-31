import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.figures.records import FigureRecord
from worldincontext.society.health.months import ends_of_months, rates
from worldincontext.territories import ISO

_FILES = "https://raw.githubusercontent.com/robert-koch-institut"
_AGS = "de-ags"
_GERMANY = "DEU"


class RobertKochProvider(DataProvider):
    """The diseases that German doctors and laboratories must report."""

    abstract = True
    publisher = "Robert Koch-Institut"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    #: The whole country, or its Länder and Kreise.
    of_country = False


class DivisionCasesProvider(RobertKochProvider):
    """Covid-19 in each Kreis, by day of report. The figures of the Länder are their sums."""

    name = "robert_koch_divisions_cases"
    display_name = "Robert Koch-Institut, Covid-19 der Länder und Kreise"
    site_url = "https://github.com/robert-koch-institut/COVID-19_7-Tage-Inzidenz_in_Deutschland"
    documentation_url = site_url
    dataset_url = (
        f"{_FILES}/COVID-19_7-Tage-Inzidenz_in_Deutschland/main/"
        "COVID-19-Faelle_7-Tage-Inzidenz_Landkreise.csv"
    )
    citation = "Robert Koch-Institut: 7-Tage-Inzidenz der COVID-19-Fälle in Deutschland"
    counted = "Cas de Covid-19 confirmés en laboratoire, au jour de leur déclaration"

    def read(self, path):
        residents, by_day = {}, defaultdict(lambda: defaultdict(int))
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                kreis = row["Landkreis_id"]
                residents[kreis] = int(row["Bevoelkerung"])
                by_day[row["Meldedatum"]][kreis] += int(row["Faelle_neu"])
        months = defaultdict(lambda: defaultdict(int))
        for day, counts in by_day.items():
            for kreis, count in counts.items():
                months[day[:7]][kreis] += count
        # The file starts on 3 January 2020, before the first case.
        ends = ends_of_months(map(date.fromisoformat, by_day))
        for (scheme, code), members in self.group(residents).items():
            added = {end: sum(months[f"{end:%Y-%m}"][kreis] for kreis in members) for end in ends}
            total = sum(residents[kreis] for kreis in members)
            yield from rates(code, scheme, code, added, total, self.counted)

    def group(self, kreise):
        if self.of_country:
            return {(ISO, _GERMANY): list(kreise)}
        members = defaultdict(list)
        for kreis in kreise:
            members[_AGS, kreis[:2]].append(kreis)
            # The source splits Berlin into its boroughs.
            members[_AGS, "11000" if kreis.startswith("11") else kreis].append(kreis)
        return members


class CountryCasesProvider(DivisionCasesProvider):
    name = "robert_koch_cases"
    display_name = "Robert Koch-Institut, Covid-19 in Deutschland"
    of_country = True


class DivisionInfluenzaProvider(RobertKochProvider):
    """Influenza in each Land, by week, with the rates of the source."""

    name = "robert_koch_divisions_influenza"
    display_name = "Robert Koch-Institut, Influenza der Länder"
    site_url = "https://github.com/robert-koch-institut/Influenzafaelle_in_Deutschland"
    documentation_url = site_url
    dataset_url = f"{_FILES}/Influenzafaelle_in_Deutschland/main/IfSG_Influenzafaelle.tsv"
    citation = "Robert Koch-Institut: Influenzafälle in Deutschland"
    counted = "Cas de grippe confirmés en laboratoire, à la semaine de leur déclaration"

    def read(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file, delimiter="\t"):
                code, week = row["Region_Id"], row["Meldewoche"]
                if row["Altersgruppe"] != "00+" or (code == "00") != self.of_country:
                    continue
                key = f"{code}/{week}"
                try:
                    year, number = week.split("-W")
                    monday = date.fromisocalendar(int(year), int(number), 1)
                    value = Decimal(row["Inzidenz"])
                    if not value.is_finite():
                        raise ValueError(value)
                except (InvalidOperation, ValueError) as error:
                    yield Rejection(key, f"Unreadable figure: {error!r}")
                    continue
                yield FigureRecord(
                    key=key,
                    country=_GERMANY if self.of_country else code,
                    scheme=ISO if self.of_country else _AGS,
                    label=row["Region"],
                    valid=TemporalRange(monday, monday + timedelta(days=7)),
                    value=value,
                    population=self.counted,
                )


class CountryInfluenzaProvider(DivisionInfluenzaProvider):
    name = "robert_koch_influenza"
    display_name = "Robert Koch-Institut, Influenza in Deutschland"
    of_country = True
