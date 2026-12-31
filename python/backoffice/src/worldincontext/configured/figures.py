"""Run a configured API like the sources written in code."""

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from data_bridge import DataProvider, Dataset, DownloadError, Rejection, fingerprint
from django.db import DatabaseError, transaction
from django_indicators.models import IndicatorDisplay, Observation, ObservationStatus
from django_temporal_core import TemporalRange
from providerkit.api import Problem, UnreachableApi

from worldincontext.figures.pipelines import FigurePipeline
from worldincontext.figures.records import FigureRecord, on_first_day

#: What the figures can keep.
_DECIMALS = Observation._meta.get_field("value").decimal_places
_MONTH = re.compile(r"(\d{4})-?M?(\d{2})")
_STATUSES = {"reported", "provisional", "estimated", "forecast"} & set(ObservationStatus.values)


def get_configured():
    """The active sources, for ``DATA_BRIDGE_PIPELINE_SOURCES``."""
    from .models import FigureSource

    related = ("api", "indicator", "unit", "code_scheme")
    try:
        with transaction.atomic():  # A missing table must not spoil the transaction around.
            sources = list(FigureSource.objects.filter(is_active=True).select_related(*related))
    except DatabaseError:  # The database is not ready: there is nothing to import yet.
        return []
    return [ConfiguredFigures(source) for source in sources]


class ConfiguredProvider(DataProvider):
    """Gives the engine what it expects, from the description of an API."""

    abstract = True
    name = "configured"  # ProviderKit wants a default, even when it is given another one.
    display_name = "Configured"
    unreachable_errors = (DownloadError, UnreachableApi)

    def __init__(self, source):
        api = source.api
        super().__init__(name=api.code, display_name=api.display_name)
        self.source = source
        self.publisher, self.license = api.publisher, api.license
        self.license_url, self.citation = api.license_url, api.citation

    def describe(self):
        # Nothing comes from the environment here, unlike for a provider written in code.
        api, source = self.source.api, self.source
        meaning = [
            api.get_digest(), source.indicator.code, source.unit.code,
            source.period, source.code_scheme.key, source.official_for,
        ]  # fmt: skip
        return Dataset(
            # Another mapping gives other figures: it is another version of the source.
            version=f"config-{fingerprint(meaning)[:12]}",
            url=api.url,
            sha256="",
            publisher=self.publisher,
            license=self.license,
            license_url=self.license_url,
            citation=self.citation,
        )

    def fetch(self, dataset, path, **query):
        return self.source.api.get_provider().fetch(path)

    def read(self, path):
        return self.source.api.get_provider().read(path)


class ConfiguredFigures(FigurePipeline):
    revision = 2  # A figure of 1 January covers the days until the next one.

    def __init__(self, source):
        self.source = source
        self.code, self.name = source.api.code, source.api.display_name
        self.provider = ConfiguredProvider(source)
        self.authority, self.support = source.authority, source.support
        self.page = source.api.site_url
        self.is_expected_everywhere = source.is_expected_everywhere
        self.indicator, self.unit = source.indicator.code, source.unit.code
        scheme = source.code_scheme.key
        self.official_for = tuple((code, scheme) for code in source.country_codes)
        days = source.refresh_days
        self.refresh_every = timedelta(days=days) if days else None

    def prepare(self):
        self.record_source()
        # Shown to the readers once an administrator publishes it.
        IndicatorDisplay.objects.get_or_create(
            indicator=self.source.indicator, defaults={"unit": self.source.unit}
        )

    def facts(self, records, dataset):
        return super().facts(map(self.to_record, records), dataset)

    def to_record(self, item):
        """The figure of a record, or why it cannot be used."""
        values = item.values
        parts = [values.get(name) for name in ("country", "period", "population")]
        # Two series about the same country and period differ by who is counted.
        key = "/".join(str(part) for part in parts if part is not None)
        if None in parts[:2]:
            key = f"record {item.number}"
        if isinstance(item, Problem):
            return Rejection(key, item.reason)
        if missing := [n for n in ("country", "period", "value") if values.get(n) is None]:
            return Rejection(key, f"No value for: {', '.join(missing)}.")
        value = str(values["value"])
        if len(value.partition(".")[2]) > _DECIMALS:
            return Rejection(key, f"{value} has too many decimals: round the field “value”.")
        status = values.get("status") or "reported"
        if status not in _STATUSES:
            return Rejection(key, f"Unknown status '{status}'.")
        published_on = values.get("published_on")
        if published_on is not None and not isinstance(published_on, date):
            return Rejection(key, "The field published_on must have the type “Date”.")
        try:
            return FigureRecord(
                key=key,
                country=str(values["country"]),
                scheme=self.source.code_scheme.key,
                label=str(values.get("label") or values["country"]),
                valid=_read_period(self.source.period, str(values["period"])),
                value=Decimal(value),
                status=status,
                population=str(values.get("population") or ""),
                published_on=published_on,
            )
        except (InvalidOperation, OverflowError, ValueError) as error:
            return Rejection(key, f"Unreadable figure: {error!r}")


def _read_period(kind, text):
    if kind == "day":
        day = date.fromisoformat(text)
        return TemporalRange(day, day + timedelta(days=1))
    if kind == "month":
        if not (found := _MONTH.fullmatch(text)):
            raise ValueError(f"'{text}' is not a month")
        first = date(int(found[1]), int(found[2]), 1)
        return TemporalRange(first, (first + timedelta(days=31)).replace(day=1))
    if not re.fullmatch(r"\d{4}", text):
        raise ValueError(f"'{text}' is not a year")
    return on_first_day(int(text)) if kind == "first_day" else TemporalRange.whole_year(int(text))
