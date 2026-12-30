"""Where telecommunication cables really lie in the European seas, as EMODnet gathers them."""

from datetime import date

from data_bridge import DataProvider, Fact, Rejection, read_geojson
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.networks.infrastructures.kinds import CABLES

#: Cogea, that gathers them, changes them once a year.
_EDITION = date(2026, 12, 21)
#: Only Orange dates its cables. The others are shown since the current borders, by convention.
_KNOWN_SINCE = date(2025, 1, 1)

#: Each country has its own words. A cable that is only approved is not there yet.
_STATES = {
    # Orange
    "sigcables": lambda row: {"1": "active", "2": "disused"}[row["status"]],
    # The nautical charts of France: 4 is "not in use" in the standard S-57.
    "shomcables": lambda row: "disused" if row["status"] == "4" else "unknown",
    "bshcontiscables": lambda row: {
        "inUse": "active", "OutOfUse": "disused", "Unknown": "unknown", "Approved": None,
    }[row["status"]],
    "cicacables": lambda row: {
        "CABLES DE TELEFONO OPERATIVOS": "active", "CABLES DE TELEFONO ABANDONADOS": "disused",
    }[row["name"]],
    "maltacables": lambda row: "unknown",
}  # fmt: skip


class EmodnetCablesProvider(DataProvider):
    name = "emodnet_cables"
    display_name = "EMODnet, telecommunication cables"
    site_url = "https://emodnet.ec.europa.eu/en/human-activities"
    documentation_url = (
        "https://ows.emodnet-humanactivities.eu/geonetwork/srv/eng/catalog.search"
        "#/metadata/39ebe289-410b-4a5d-88a4-51bfcde538de"
    )
    publisher = "EMODnet"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    # Not the British layer: it has the cables between oil platforms.
    dataset_url = (
        "https://ows.emodnet-humanactivities.eu/wfs?service=WFS&version=2.0.0&request=GetFeature"
        "&outputFormat=application/json&srsName=EPSG:4326&typeNames="
        + "".join(f"(emodnet:{layer})" for layer in _STATES)
    )
    citation = (
        "EMODnet Human Activities, Cables, Telecommunication, Actual Routes (Cogea, 2026), from "
        "Orange SIGCables, Shom, BSH, CICA and the University of Malta, CC BY 4.0"
    )

    def read(self, path):
        for item in read_geojson(path):
            key, row = item["id"], item["properties"]
            try:
                state = _STATES[key.split(".")[0]](row)
                if state:
                    yield Fact(key, _cable(row, state, item["geometry"]))
            except (KeyError, ValueError) as error:
                yield Rejection(key, f"Unreadable cable: {error!r}")


def _cable(row, state, shape):
    laid, removed = _year(row.get("inst_year")), _year(row.get("dism_year"))
    return InfrastructureFact(
        kind=CABLES,
        category=state,
        shape=shape,
        valid=TemporalRange(
            laid or PartialDate.unknown(),
            # A cable out of service often stays on the seabed, but nobody looks after it.
            removed or (PartialDate.open() if state == "active" else PartialDate.unknown()),
        ),
        seen_on=_KNOWN_SINCE,
        # In Spain, the name only says the state.
        name=""
        if "TELEFONO" in (row.get("name") or "")
        else row.get("name") or row.get("name_") or "",
        published_on=_EDITION,
    )


def _year(text):
    """Of ``01/05/1995``. The days are too often the first of January to be trusted."""
    return PartialDate.year(int(text[-4:])) if text else None
