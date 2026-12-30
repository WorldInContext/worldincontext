"""The other codes of countries that sources use, and their ISO 3166-1 alpha-3 codes.

From World Population Prospects 2024 of the United Nations.
"""

import csv
from functools import cache
from pathlib import Path


@cache
def _rows():
    with (Path(__file__).parent / "country_numbers.csv").open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


@cache
def codes_of_numbers():
    """By number of the statistics offices."""
    return {int(row["number"]): row["alpha3"] for row in _rows()}


@cache
def codes_of_alpha2():
    return {row["alpha2"]: row["alpha3"] for row in _rows()}
