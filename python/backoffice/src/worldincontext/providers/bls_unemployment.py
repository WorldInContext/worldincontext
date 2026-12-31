import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation

import requests
from data_bridge import DataProvider, DownloadError, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

#: The 50 states, the District of Columbia and Puerto Rico.
_STATES = [f"{code:02}" for code in range(1, 57) if code not in (3, 7, 14, 43, 52)] + ["72"]
#: Seasonally adjusted, statewide, unemployment rate.
_SERIES = "LASST{state}0000000000003"
#: Without a key, the service gives 25 series and 10 years at a time, 25 times a day.
_SERIES_AT_ONCE = 25
_YEARS_AT_ONCE = 10
_FIRST_YEAR = 2007
_UNAVAILABLE = "-"
_PRELIMINARY = "P"


class StateUnemploymentProvider(DataProvider):
    """The unemployment rate of the states since 2007, month by month, from the American BLS.

    Free, without account nor key. The limit of 25 requests a day is by address: it can already
    be reached where many share one. The counties would take hundreds of requests, and the
    whole files are not open to programs.
    """

    name = "bls_state_unemployment"
    display_name = "BLS, Local Area Unemployment Statistics"
    site_url = "https://www.bls.gov/lau/"
    documentation_url = "https://www.bls.gov/developers/"
    publisher = "U.S. Bureau of Labor Statistics"
    license = "Domaine public"
    license_url = "https://www.bls.gov/opub/copyright-information.htm"
    dataset_url = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
    citation = "BLS, Local Area Unemployment Statistics, seasonally adjusted state rates"

    def fetch(self, dataset, path):
        answers = []
        for start in range(_FIRST_YEAR, date.today().year + 1, _YEARS_AT_ONCE):
            for first in range(0, len(_STATES), _SERIES_AT_ONCE):
                states = _STATES[first : first + _SERIES_AT_ONCE]
                query = {
                    "seriesid": [_SERIES.format(state=state) for state in states],
                    "startyear": str(start),
                    "endyear": str(start + _YEARS_AT_ONCE - 1),
                }
                answers += _ask(dataset.url, query)
        text = json.dumps(answers, sort_keys=True).encode()
        path.write_bytes(text)
        return hashlib.sha256(text).hexdigest()

    def read(self, path):
        known = {_SERIES.format(state=state): state for state in _STATES}
        missing = set(known)
        for series in json.loads(path.read_text(encoding="utf-8")):
            state = known.get(series["seriesID"])
            if state is None:
                yield Rejection(series["seriesID"], "Unknown series.")
                continue
            if series["data"]:
                missing.discard(series["seriesID"])
            for figure in series["data"]:
                if figure["value"] != _UNAVAILABLE:
                    yield _read_figure(state, figure)
        for code in sorted(missing):
            yield Rejection(code, "The source has no figure for this state.")


def _ask(url, query):
    try:
        response = requests.post(url, json=query, timeout=60)
        response.raise_for_status()
        answer = response.json()
    except (requests.RequestException, ValueError) as error:
        raise DownloadError(f"{url}: {error}") from error
    if answer.get("status") != "REQUEST_SUCCEEDED":
        # Such as the daily limit, answered with a status 200.
        raise DownloadError(f"{url}: {' '.join(answer.get('message', []))}")
    return answer["Results"]["series"]


def _read_figure(state, figure):
    key = f"{state}/{figure['year']}-{figure['period']}"
    try:
        year, month = int(figure["year"]), int(figure["period"].removeprefix("M"))
        # The month 13 would be the mean of the year.
        end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        marks = {note.get("code") for note in figure["footnotes"]}
        return PopulationRecord(
            key=key,
            country=state,
            scheme="us-fips",
            label=state,
            valid=TemporalRange(date(year, month, 1), end),
            value=Decimal(figure["value"]),
            status="provisional" if _PRELIMINARY in marks else "reported",
            population="Population active de 16 ans ou plus, corrigée des saisons",
        )
    except (InvalidOperation, ValueError) as error:
        return Rejection(key, f"Unreadable figure: {error!r}")
