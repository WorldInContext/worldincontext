from datetime import date, timedelta
from decimal import Decimal

from data_bridge import Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .destatis_divisions import (
    MUNICIPALITY,
    DestatisDivisionsProvider,
    basis,
    first_day,
    name_after,
)


class DestatisGemeindenProvider(DestatisDivisionsProvider):
    """The population of the municipalities of Germany, within the limits of each year.

    Before 1998, the register exists but no source gives their outlines.
    """

    name = "destatis_gemeinden"
    since = date(1998, 12, 31)

    def read_edition(self, edition):
        land, number = edition.column("Land"), edition.column("Gem")
        population = edition.column("insgesamt")
        start = first_day(edition.counted_on)
        found = {}
        for row in edition.rows:
            if str(row[0]).strip() != MUNICIPALITY:
                continue
            # Land, Regierungsbezirk, that can be left empty instead of 0, Kreis, municipality.
            parts = [str(row[n] or "").strip() for n in (*range(land, land + 3), number)]
            code = f"{parts[0]}{parts[1] or 0}{parts[2]}{parts[3]}"
            if len(code) != 8:
                raise ValueError(f"'{code}' is not the code of a municipality")
            key = f"{code}/{edition.name}"
            value = row[population] if len(row) > population else None
            if value in (None, "", "-"):  # Some editions leave the uninhabited forests empty.
                continue
            if value == "/":
                yield Rejection(key, "The figure of this municipality was not published.")
                continue
            # A forest that lies in two tourist regions has two rows.
            if code in found:
                if found[code] != value:
                    raise ValueError(f"'{code}' has two figures")
                continue
            found[code] = value
            yield PopulationRecord(
                key=key,
                country=code,
                scheme="de-ags",
                label=name_after(row, land),
                valid=TemporalRange(start, start + timedelta(days=1)),
                coded_on=edition.limits_on,
                value=Decimal(int(value)),
                population=f"Population{basis(edition.name)}",
            )
        if not found:
            raise ValueError("no figure was found")
