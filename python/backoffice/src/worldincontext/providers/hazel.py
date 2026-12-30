"""What the lists of earthquakes and of eruptions of the NOAA have in common."""

import json
import tempfile
from pathlib import Path

from .files import download

_API = "https://www.ngdc.noaa.gov/hazel/hazard-service/api/v1"
#: When the number is not known, the source gives an order of magnitude. 0 is "none".
_ORDERS = {
    1: "de 1 à 50 morts",
    2: "de 51 à 100 morts",
    3: "de 101 à 1 000 morts",
    4: "plus de 1 000 morts",
}


def download_events(kind):
    """Every event of ``earthquakes`` or ``volcanoes``, as one JSON text."""
    events, page, pages = [], 1, 1
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "page"
        while page <= pages:
            download(f"{_API}/{kind}?page={page}", file)
            answer = json.loads(file.read_bytes())
            events += answer["items"]
            page, pages = page + 1, answer["totalPages"]
    return json.dumps(sorted(events, key=lambda event: event["id"]), ensure_ascii=False)


def deaths_of(event):
    """The deaths of an event and of what it caused, such as a tsunami. None if not known."""
    return max(event.get("deathsTotal") or 0, event.get("deaths") or 0) or None


def about_deaths(event):
    """What the source says when it has no number. Empty if it says nothing."""
    order = event.get("deathsAmountOrderTotal", event.get("deathsAmountOrder"))
    if deaths_of(event) or order not in _ORDERS:
        return ""
    return f"Nombre de morts inconnu, estimé à l'ordre de grandeur : {_ORDERS[order]}."
