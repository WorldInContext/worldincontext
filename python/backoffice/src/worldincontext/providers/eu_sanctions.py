"""The sanctions of the European Union and of the United Nations that are in force."""

import json
import re
from datetime import UTC, date, datetime

from data_bridge import DataProvider, Rejection
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.links.records import ORGANIZATION, LinkRecord, Partner

from .country_codes import codes_of_alpha2

SANCTIONS = "sanctions"

_AUTHORITIES = {
    "EU": Partner("Q458", "Union européenne", ORGANIZATION),
    "UN": Partner("Q1065", "Organisation des Nations unies", ORGANIZATION),
}
#: Legal protections of European companies: no country is sanctioned by them.
_PROTECTIONS = {
    "Prohibition to satisfy claims",
    "Protection against the effects of the extra-territorial application of third-country's "
    "legislation",
}
#: The source puts these under Ukraine, but they answer to the actions of Russia.
_AIMED_AT_RUSSIA = {36, 37, 52}
#: The reason of each regime, in French: the source is in English.
_REASONS = {
    1: "Talibans",
    2: "répression et participation à la guerre contre l'Ukraine",
    4: "accords de paix de Dayton",
    7: "violences politiques",
    8: "coup d'État et répression",
    9: "conflit armé",
    10: "répression de la place Tian'anmen en 1989",
    11: "conflit armé",
    14: "violences du 28 septembre 2009",
    15: "coup d'État de 2012",
    17: "droits humains",
    18: "programme nucléaire",
    19: "ancien régime de Saddam Hussein",
    20: "armes de destruction massive",
    21: "résolution 1701 de l'ONU",
    22: "attentat de Beyrouth du 14 février 2005",
    23: "conflit armé",
    25: "écoles en alphabet latin de Transnistrie",
    26: "guerre contre l'Ukraine, sanctions économiques",
    29: "conflit armé",
    30: "conflit armé",
    31: "conflit armé",
    32: "répression et guerre civile",
    33: "détournement de fonds publics",
    34: "attentat de Beyrouth du 14 février 2005",
    35: "détournement de fonds publics",
    36: "atteinte à l'intégrité territoriale de l'Ukraine",
    37: "annexion de la Crimée et de Sébastopol",
    39: "conflit armé",
    40: "situation du pays",
    42: "situation du pays",
    44: "démocratie et droits humains",
    48: "démocratie et droits humains",
    49: "forages en Méditerranée orientale",
    51: "crise politique",
    52: "occupation de régions de l'Ukraine",
    54: "gangs et violences",
    55: "déstabilisation du pays",
    56: "aide militaire à la Russie",
    57: "obstacles à la transition politique",
    58: "coup d'État de 2023",
    59: "démocratie et État de droit",
    61: "répression intérieure",
    63: "actions de déstabilisation à l'étranger",
}
#: What the measures are, in the order to tell them. Any other one is about trade.
_MEASURES = (
    ("embargo sur les armes", re.compile(r"^arms|firearms", re.I)),
    ("avoirs gelés", re.compile(r"asset freeze", re.I)),
    ("interdictions d'entrée", re.compile(r"admission", re.I)),
    ("mesures financières", re.compile(r"financial|investments", re.I)),
    ("restrictions de commerce ou de services", re.compile("")),
)
_ACT_DATE = re.compile(r"^\d{2}\.\d{2}\.\d{4}")
_ACT_YEARS = (
    re.compile(r"S/RES/\d+ ?\((\d{4})\)"),
    re.compile(r"No \d+/(\d{4}|\d{2})\b"),
    re.compile(r"\b((?:19|20)\d{2})/\d+"),
    re.compile(r"\b\d+/((?:19|20)\d{2})\b"),
    re.compile(r"\b(\d{2})/\d+/CFSP"),
)


class EuSanctionsProvider(DataProvider):
    """Those of the past are not there, nor those of a single country such as the United States."""

    name = "eu_sanctions"
    display_name = "EU Sanctions Map"
    site_url = "https://www.sanctionsmap.eu/"
    publisher = "Union européenne"
    license = "CC BY 4.0"
    license_url = "https://commission.europa.eu/legal-notice_en"
    dataset_url = "https://www.sanctionsmap.eu/api/v1/regime"
    citation = "EU Sanctions Map"

    def read(self, path):
        regimes = json.loads(path.read_bytes())["data"]
        for regime in sorted(regimes, key=lambda regime: regime["id"]):
            country = regime["country"]["data"]
            measures = {
                measure["type"]["data"]["title"]
                for measure in regime["measures"]["data"]
                if not measure["suspend"]
            }
            # Without a country, it is about a subject such as terrorism.
            if not country or measures <= _PROTECTIONS:
                continue
            try:
                yield from _links(regime, country, measures - _PROTECTIONS)
            except ValueError as error:
                yield Rejection(f"regime/{regime['id']}", f"{regime['specification']}: {error}")


def _links(regime, country, measures):
    number = regime["id"]
    code = "RUS" if number in _AIMED_AT_RUSSIA else codes_of_alpha2().get(country["code"])
    if code is None:
        raise ValueError(f"unknown country {country['code']}.")
    names = regime["adopted_by"]["data"]["title"].split(" and ")
    if unknown := set(names) - set(_AUTHORITIES):
        raise ValueError(f"unknown authority {sorted(unknown)}.")
    kinds = {next(name for name, words in _MEASURES if words.search(title)) for title in measures}
    ordered = ", ".join(name for name, _ in _MEASURES if name in kinds)
    reason = _REASONS.get(number, regime["specification"])
    for name in names:
        yield LinkRecord(
            key=f"{number}/{name}",
            kind=SANCTIONS,
            origin=_AUTHORITIES[name],
            destination=Partner(code, country["title"]),
            valid=TemporalRange(_start(regime, name), PartialDate.open()),
            code=str(number),
            title=f"{reason[:1].upper()}{reason[1:]} : {ordered}"[:300],
            evidence=f"{EuSanctionsProvider.site_url}#/main/details/{number}/",
        )


def _start(regime, authority):
    """In the year of the oldest act that is given: the source does not say when it started."""
    numbers = [act["number"] or "" for act in regime["legal_acts"]["data"]]
    own = [number for number in numbers if ("S/RES" in number) == (authority == "UN")]
    years = [year for year in map(_year, own) if year] or [
        year for year in map(_year, numbers) if year
    ]
    if not years:
        if not regime["amendment"]:
            raise ValueError("no date.")
        years = [datetime.fromtimestamp(regime["amendment"], UTC).year]
    return PartialDate.between(date(min(years), 1, 1), date(min(years), 12, 31))


def _year(number):
    number = _ACT_DATE.sub("", number)
    for words in _ACT_YEARS:
        if found := words.search(number):
            year = int(found[1])
            return year if year > 99 else 1900 + year
    return None
