from collections import Counter

from data_bridge import DataProvider, read_geojson
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.geography.borders.records import BorderRecord

#: Languages of the names, by suffix of the columns.
_LANGUAGES = {
    "ar": "AR", "bn": "BN", "de": "DE", "el": "EL", "en": "EN", "es": "ES", "fa": "FA",
    "fr": "FR", "he": "HE", "hi": "HI", "hu": "HU", "id": "ID", "it": "IT", "ja": "JA",
    "ko": "KO", "nl": "NL", "pl": "PL", "pt": "PT", "ru": "RU", "sv": "SV", "tr": "TR",
    "uk": "UK", "ur": "UR", "vi": "VI", "zh-Hans": "ZH", "zh-Hant": "ZHT",
}  # fmt: skip
_TYPES = {
    "Sovereign country": "sovereign-country",
    "Sovereignty": "sovereign-country",
    "Country": "country",
    "Dependency": "dependency",
    "Disputed": "disputed",
    "Indeterminate": "indeterminate",
}


class NaturalEarthProvider(DataProvider):
    """The countries of today, as they are controlled in fact."""

    name = "natural_earth"
    display_name = "Natural Earth, countries 1:50m"
    site_url = "https://www.naturalearthdata.com/"
    documentation_url = (
        "https://www.naturalearthdata.com/downloads/50m-cultural-vectors/50m-admin-0-countries-2/"
    )
    publisher = "Natural Earth"
    license = "Public domain"
    license_url = "https://www.naturalearthdata.com/about/terms-of-use/"
    dataset_version = "5.1.2"
    dataset_url = (
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
        "ne_50m_admin_0_countries.geojson"
    )
    dataset_sha256 = "3e458fc036ad0a66411f2c1e6cac49c5d7bfb81cb1123bc513b22511a2b7fdeb"
    citation = "Natural Earth 5.1.2, Admin 0 countries 1:50m, https://www.naturalearthdata.com/"

    def read(self, path):
        countries = [(item["properties"], item["geometry"]) for item in read_geojson(path)]
        official = Counter(row["ISO_A3"] for row, _ in countries)
        extended = Counter(row["ISO_A3_EH"] for row, _ in countries)
        for row, geometry in countries:
            iso = row["ISO_A3"]
            # France and Norway only have a code in the second column, where dependencies also
            # repeat the code of their country.
            if iso == "-99" and extended[row["ISO_A3_EH"]] == 1 and not official[row["ISO_A3_EH"]]:
                iso = row["ISO_A3_EH"]
            yield BorderRecord(
                territory=row["ADM0_A3"],
                label=row["ADMIN"],
                # The file describes the present. Its pipeline says from when it is used.
                valid=TemporalRange(PartialDate.open(), PartialDate.open()),
                geometry=geometry,
                type=_TYPES[row["TYPE"]],
                names={tag: row[f"NAME_{suffix}"] for tag, suffix in _LANGUAGES.items()},
                codes={
                    "wikidata": row["WIKIDATAID"],
                    "iso-3166-1-alpha-3": "" if iso == "-99" else iso,
                },
            )
