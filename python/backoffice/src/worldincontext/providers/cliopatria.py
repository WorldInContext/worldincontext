from data_bridge import DataProvider, Rejection, read_geojson
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.geography.borders.records import BorderRecord

#: States that still exist, but to which Cliopatria gives another item or one shared with others,
#: with their own Wikidata item. Checked by hand against the outlines and items of Natural Earth:
#: everything else relies on the identifiers of the source.
_PRESENT_STATES = {
    "French Fifth Republic": "Q142",
    "Second Republic of Austria": "Q40",
    "Third Hellenic Republic": "Q41",
    "Éire": "Q27",
    "Democratic People's Republic of Korea": "Q423",
    "Democratic Republic of the Congo": "Q974",
    "Denmark": "Q35",
    "Equatorial Guinea": "Q983",
    "Georgia": "Q230",
    "Guinea": "Q1006",
    "Hungary": "Q28",
    "Japan": "Q17",
    "Lebanon": "Q822",
    "Luxembourg": "Q32",
    "Mali Federation": "Q912",  # Drawn until 2024, although the federation only lasted in 1960.
    "Mexico": "Q96",
    "Micronesia": "Q702",
    "People's Republic of China": "Q148",
    "Republic of Albania": "Q222",
    "Republic of Bulgaria": "Q219",
    "Republic of Korea": "Q884",
    "Republic of Yemen": "Q805",
    "Republic of the Congo": "Q971",
    "Romania": "Q218",
    "Slovakia": "Q214",
    "Syria": "Q858",
    "Ukraine": "Q212",
}
#: The same, from a year on: before it, the name designates something else.
_PRESENT_STATES_SINCE = {
    "Kingdom of Great Britain": (1801, "Q145"),
    "Republic of China": (1950, "Q865"),
    "Sultanate of Brunei": (1987, "Q921"),
}

#: States that still exist, by the name of the regimes that governed the same land before the
#: present one: (name of the state, first and last years in which a period starts). They are one
#: territory whose name changed. Checked by hand: the outlines cover each other, and never exist
#: together. A state that split, merged or had another land is not here, such as Czechoslovakia
#: or the USSR.
EARLIER_NAMES = {
    "French Fourth Republic": ("French Fifth Republic", 1945, 1957),
    "Kingdom of Afghanistan": ("Afghanistan", 1926, 1972),
    "Republic of Afghanistan": ("Afghanistan", 1973, 1978),
    "Mujahideen": ("Afghanistan", 1987, 1995),
    "Albania": ("Republic of Albania", 1912, 1945),
    "People's Socialist Republic of Albania": ("Republic of Albania", 1946, 1990),
    "Brazilian Republic": ("Republic of Brazil", 1890, 1966),
    "Unitary State of Brazil": ("Republic of Brazil", 1932, 1945),
    "Federated Republic of Brazil": ("Republic of Brazil", 1967, 1986),
    "Kingdom of Bulgaria": ("Republic of Bulgaria", 1947, 1947),
    "People's Republic of Bulgaria": ("Republic of Bulgaria", 1948, 1990),
    "Khmer Rouge": ("Kingdom of Cambodia", 1976, 1978),
    "People's Republic of Kampuchea": ("Kingdom of Cambodia", 1979, 1995),
    "Belgian Congo": ("Democratic Republic of the Congo", 1922, 1959),
    "Zaire": ("Democratic Republic of the Congo", 1973, 1995),
    "Republic of Cuba": ("Communist Cuba", 1905, 1957),
    "Kingdom of Egypt": ("Arab Republic of Egypt", 1922, 1952),
    "Republic of Egypt": ("Arab Republic of Egypt", 1953, 1957),
    "United Arab Republic": ("Arab Republic of Egypt", 1960, 1972),
    "Kingdom of Greece": ("Third Hellenic Republic", 1945, 1966),
    "Greek junta": ("Third Hellenic Republic", 1967, 1975),
    "Hungarian People's Republic": ("Hungary", 1950, 1989),
    "Hungarian Nationalists": ("Hungary", 1956, 1957),
    "Pahlavi Dynasty": ("Islamic Republic of Iran", 1924, 1978),
    "Kingdom of Iraq": ("Republic of Iraq", 1932, 1957),
    "Iraqi Republic": ("Republic of Iraq", 1960, 2005),
    "State of Kuwait": ("Kuwait", 1961, 1989),
    "Kingdom of Laos": ("Communist Laos", 1956, 1975),
    "Kingdom of Libya": ("State of Libya", 1953, 1968),
    "Libyan Arab Republic": ("State of Libya", 1969, 2013),
    "Mongolian People's Republic": ("Mongolia", 1926, 1991),
    "Burma": ("Union of Myanmar", 1948, 1989),
    "Portuguese Republic": ("Portugal", 1911, 1925),
    # Until 1975: the outline drawn under this name since 1979 is Cabinda, which is Angolan.
    "Estado Novo": ("Portugal", 1926, 1975),
    "Kingdom of Romania": ("Romania", 1919, 1947),
    "Socialist Republic of Romania": ("Romania", 1948, 1989),
    "Francoist Spain": ("Kingdom of Spain", 1939, 1975),
    "Second Syrian Republic": ("Syria", 1946, 1957),
    "Republic of Syria": ("Syria", 1961, 1962),
    "Ba'athist Syria": ("Syria", 1963, 1966),
    "Arab Socialist Ba'ath Party": ("Syria", 1967, 1972),
    "New Hebrides": ("Vanuatu", 1890, 1982),
    "Rhodesia": ("Republic of Zimbabwe", 1967, 1978),
    "Zimbabwe Rhodesia": ("Republic of Zimbabwe", 1979, 1982),
}


class CliopatriaProvider(DataProvider):
    """The political entities of the world from 3400 BCE to 2024, year by year."""

    name = "cliopatria"
    display_name = "Cliopatria"
    site_url = "https://github.com/Seshat-Global-History-Databank/cliopatria"
    documentation_url = "https://doi.org/10.1038/s41597-025-04516-9"
    publisher = "Seshat Global History Databank"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_version = "0.2.1"
    dataset_url = (
        "https://raw.githubusercontent.com/Seshat-Global-History-Databank/cliopatria/v0.2.1/"
        "cliopatria.geojson.zip"
    )
    dataset_sha256 = "e10a4e429fca708788ff9e7572a95fce801fae55852d217cffabc1c59cd4eed4"
    citation = (
        "Cliopatria 0.2.1, Seshat Global History Databank, CC BY 4.0, "
        "https://doi.org/10.1038/s41597-025-04516-9 (outlines repaired where invalid)"
    )

    def read(self, path):
        for item in read_geojson(path):
            row = item["properties"]
            name, first, last = row["Name"], row["FromYear"], row["ToYear"]
            if last < 1:
                yield Rejection(
                    f"shape/{name}/{first}",
                    f"{-first} BCE to {-last} BCE: dates before year 1 cannot be recorded yet.",
                )
                continue
            # A pair of parentheses marks what is made of other entities.
            is_relation = row["Type"] == "RELATION"
            is_group = is_relation or name.startswith("(")
            yield BorderRecord(
                territory=_state(row),
                label=_state(row),
                valid=TemporalRange(
                    PartialDate.year(first) if first >= 1 else PartialDate.open(),
                    # The last year is included, so the entity ends during the next one at most.
                    PartialDate.year(last + 1),
                ),
                geometry=item["geometry"],
                type="polity-relation" if is_relation else "polity-group" if is_group else "polity",
                names={"en": name.strip("()")},
                codes={"wikidata": _item(row)},
                is_group=is_group,
                part_of=tuple(filter(None, row["MemberOf"].split(";"))),
            )


def _state(row):
    """The name that identifies the state, whatever its regime."""
    state, since, until = EARLIER_NAMES.get(row["Name"], (None, 0, 0))
    return state if state and since <= row["FromYear"] <= until else row["Name"]


def _item(row):
    since, item = _PRESENT_STATES_SINCE.get(row["Name"], (None, None))
    if item and row["FromYear"] >= since:
        return item
    return _PRESENT_STATES.get(row["Name"], row["Wikidata"])
