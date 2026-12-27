"""The municipalities of Germany, to place what is only known by its town."""

from collections import defaultdict
from decimal import Decimal

from data_bridge import DataProvider, Fact
from django_public_works.loading import PlaceFact

from .layers import zipped_layer

MUNICIPALITY = "ags"
#: The districts, by the European code that the public contracts also use.
DISTRICT = "nuts"

_FILE = "vg250_ebenen_0101/DE_VG250.gpkg"


class BkgPlacesProvider(DataProvider):
    """Municipalities, with a point in their main town, and districts."""

    name = "bkg_places"
    display_name = "BKG, VG250, Gemeinden"
    site_url = "https://www.bkg.bund.de"
    documentation_url = "https://gdz.bkg.bund.de/index.php/default/open-data.html"
    publisher = "Bundesamt für Kartographie und Geodäsie (BKG)"
    # Not the licence of VG-Hist: this one is in the file nutzungsbedingungen_vg250.pdf.
    license = "dl-de/by-2-0"
    license_url = "https://www.govdata.de/dl-de/by-2-0"
    dataset_version = "VG250 01.01.2026"
    dataset_url = (
        "https://daten.gdz.bkg.bund.de/produkte/vg/vg250_ebenen_0101/2026/"
        "vg250_01-01.utm32s.gpkg.ebenen.zip"
    )
    # The wording is the one that the BKG asks for, followed by what we changed.
    citation = (
        "© BKG (2026) dl-de/by-2-0, https://www.bkg.bund.de, "
        "https://www.govdata.de/dl-de/by-2-0, Datenquellen: "
        "https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_vg_nuts.pdf "
        "(VG250, points only)"
    )

    def read(self, path):
        # Hanau left its district in 2026, but both still have the same European code.
        names = defaultdict(list)
        for code, name in districts(path).values():
            names[code].append(name)
        for code, together in names.items():
            # Without a point: the works of a district are not in its main town.
            yield self._fact(DISTRICT, code, "district", ", ".join(sorted(together)))
        for code, name, longitude, latitude in municipalities(path):
            yield self._fact(MUNICIPALITY, code, "municipality", name, longitude, latitude)

    def _fact(self, scheme, code, level, name, longitude=None, latitude=None):
        return Fact(
            f"{scheme}/{code}",
            PlaceFact(
                scheme=scheme,
                code=code,
                level=level,
                name=name,
                longitude=longitude,
                latitude=latitude,
                citation=self.citation,
            ),
        )


def districts(path):
    """European code and name of each district, by the start of the codes of its municipalities."""
    with zipped_layer(path, _FILE, "vg250_krs") as layer:
        # Some districts have several areas, such as those on the coast.
        return {
            row.get("AGS"): (row.get("NUTS"), f"{row.get('GEN')} ({row.get('BEZ')})")
            for row in layer
        }


def municipalities(path):
    """Code, name, longitude and latitude of each municipality."""
    with zipped_layer(path, _FILE, "vg250_pk") as layer:
        return [
            (row.get("AGS"), row.get("GEN"), _degrees(row, "LON_DEZ"), _degrees(row, "LAT_DEZ"))
            for row in layer
        ]


def _degrees(row, column):
    return Decimal(f"{row.get(column):.6f}")
