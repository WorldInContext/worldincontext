from data_bridge import DataProvider, Rejection, read_geojson
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.borders.records import BorderRecord

#: Regimes under which Cliopatria describes a state that still exists, with the Wikidata item of
#: that state. Checked by hand: everything else relies on the identifiers of the source.
_PRESENT_STATES = {
    "French Fifth Republic": "Q142",
    "Second Republic of Austria": "Q40",
    "Third Hellenic Republic": "Q41",
    "Éire": "Q27",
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
                territory=name,
                label=name,
                valid=TemporalRange(
                    PartialDate.year(first) if first >= 1 else PartialDate.open(),
                    # The last year is included, so the entity ends during the next one at most.
                    PartialDate.year(last + 1),
                ),
                geometry=item["geometry"],
                type="polity-relation" if is_relation else "polity-group" if is_group else "polity",
                names={"en": name.strip("()")},
                codes={"wikidata": _PRESENT_STATES.get(name, row["Wikidata"])},
                is_group=is_group,
                part_of=tuple(filter(None, row["MemberOf"].split(";"))),
            )
