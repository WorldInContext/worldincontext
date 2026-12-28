"""The grids of the Climate Change Knowledge Portal of the World Bank.

The portal gives the same form to the measures (ERA5) and to the projections (CMIP6, IPCC): one
figure for each cell of a grid that covers the world. It gives no figure for a territory.
"""

import re
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import netCDF4
import numpy as np
from data_bridge import DataProvider, DownloadError

from .files import download_all, download_text

_BUCKET = "https://wbg-cckp.s3.amazonaws.com/"
_OCEAN = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
    "ne_50m_ocean.geojson"
)
#: Archive member that has the outline of the oceans.
OCEAN = "ocean.geojson"
_KEY = re.compile(r"<Key>([^<]+)</Key>")

#: The future where the emissions stay close to those of today until 2050, then decrease.
SCENARIO = "ssp245"
#: Averages of twenty years, because the models say nothing about the weather of one year.
_PERIODS = ((2020, 2039), (2040, 2059), (2060, 2079), (2080, 2099))
_SEA_YEARS = (2050, 2100, 2150)


@dataclass(frozen=True)
class Layer:
    """What a source says about the whole world for one period: ``first`` to ``last`` year."""

    first: int
    last: int
    #: By row from the south, then by column from longitude -180. Masked without a figure.
    values: np.ma.MaskedArray


class ClimatePortalProvider(DataProvider):
    abstract = True
    site_url = "https://climateknowledgeportal.worldbank.org/"
    documentation_url = "https://worldbank.github.io/climateknowledgeportal/"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_url = _BUCKET

    def __init__(self, variable, **options):
        super().__init__(**options)
        #: Code of the measure in the portal, such as ``tas``.
        self.variable = variable

    def read(self, path):
        """The layers, from the oldest."""
        with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory() as folder:
            for name in sorted(archive.namelist()):
                if name.endswith(".nc"):
                    with netCDF4.Dataset(archive.extract(name, folder)) as file:
                        yield from self.read_layers(name, file)
                    Path(folder, name).unlink()

    def read_layers(self, name, file):
        raise NotImplementedError


class ObservedClimateProvider(ClimatePortalProvider):
    """ERA5: the weather of each year since 1950, rebuilt from all the measures of the time."""

    name = "climate_portal_era5"
    display_name = "ERA5, Climate Change Knowledge Portal"
    publisher = "Copernicus (ECMWF), Banque mondiale"
    dataset_version = "era5-x0.25"
    citation = (
        "ERA5, Copernicus Climate Change Service (ECMWF), doi:10.24381/cds.143582cf, d'après le "
        "Climate Change Knowledge Portal de la Banque mondiale, doi:10.57966/128g-6s70 (CC BY 4.0)"
    )

    def __init__(self, variable):
        super().__init__(variable, name=f"{self.name}_{variable}")

    def fetch(self, dataset, path):
        folder = f"data/era5-x0.25/{self.variable}/era5-x0.25-historical/"
        listing = download_text(f"{_BUCKET}?list-type=2&prefix={folder}timeseries-")
        yearly = re.compile(rf"timeseries-{self.variable}-annual-mean_.*_mean_1950-\d{{4}}\.nc")
        names = [key.removeprefix(folder) for key in _KEY.findall(listing)]
        found = sorted(name for name in names if yearly.fullmatch(name))
        if not found:
            raise DownloadError(f"No yearly figures of {self.variable} in {folder}")
        return download_all({found[-1]: f"{_BUCKET}{folder}{found[-1]}"}, path)

    def read_layers(self, name, file):
        years = netCDF4.num2date(file["time"][:], file["time"].units)
        grid = file[f"timeseries-{self.variable}-annual-mean"]
        for position, day in enumerate(years):
            yield Layer(day.year, day.year, _checked(grid[position], (721, 1440)))


class ProjectedClimateProvider(ClimatePortalProvider):
    """CMIP6: how much the climate would change, for the median of about thirty models."""

    name = "climate_portal_cmip6"
    display_name = "CMIP6, Climate Change Knowledge Portal"
    publisher = "Banque mondiale, d'après les modèles CMIP6 du GIEC"
    dataset_version = f"cmip6-x0.25-{SCENARIO}"
    citation = (
        "CMIP6 (World Climate Research Programme), médiane des modèles, scénario SSP2-4.5, "
        "d'après le Climate Change Knowledge Portal de la Banque mondiale, "
        "doi:10.57966/b54h-7s87 (CC BY 4.0)"
    )

    def __init__(self, variable):
        super().__init__(variable, name=f"{self.name}_{variable}")

    def fetch(self, dataset, path):
        folder = f"{_BUCKET}data/cmip6-x0.25/{self.variable}/ensemble-all-{SCENARIO}/"
        names = [
            f"anomaly-{self.variable}-annual-mean_cmip6-x0.25_ensemble-all-{SCENARIO}"
            f"_climatology_median_{first}-{last}.nc"
            for first, last in _PERIODS
        ]
        return download_all({name: folder + name for name in names}, path)

    def read_layers(self, name, file):
        first, last = map(int, name.removesuffix(".nc").rpartition("_")[2].split("-"))
        grid = file[f"anomaly-{self.variable}-annual-mean"]
        yield Layer(first, last, _checked(grid[0], (721, 1440)))


class SeaLevelProvider(ClimatePortalProvider):
    """How much the sea would rise, for the median of the projections of the IPCC (AR6)."""

    name = "climate_portal_sea_level"
    display_name = "Sea level projections of the IPCC, Climate Change Knowledge Portal"
    publisher = "GIEC (NASA), Banque mondiale"
    dataset_version = f"nasa-cmip6-v1-{SCENARIO}"
    citation = (
        "Projections du niveau de la mer du 6e rapport du GIEC (Fox-Kemper et al. 2021 ; Kopp et "
        "al. 2023 ; Garner et al. 2021, doi:10.5281/zenodo.5914709), médiane, scénario SSP2-4.5, "
        "d'après la NASA et le Climate Change Knowledge Portal de la Banque mondiale (CC BY 4.0). "
        "Côtes : Natural Earth 5.1.2"
    )

    def __init__(self):
        super().__init__("msl")

    def fetch(self, dataset, path):
        folder = f"{_BUCKET}data/nasa-msl-x1/msl/nasa-cmip6-v1-{SCENARIO}/"
        names = [
            f"climatology-msl-annual-mean_nasa-msl-x1_nasa-cmip6-v1-{SCENARIO}"
            f"_climatology_median_{year}.nc"
            for year in _SEA_YEARS
        ]
        return download_all({**{name: folder + name for name in names}, OCEAN: _OCEAN}, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            yield archive.read(OCEAN)
        yield from super().read(path)

    def read_layers(self, name, file):
        year = int(name.removesuffix(".nc").rpartition("_")[2])
        yield Layer(year, year, _checked(file["climatology-msl-annual-mean"][0], (180, 360)))


def _checked(values, shape):
    if values.shape != shape:
        raise ValueError(f"The grid has changed: {values.shape} instead of {shape}")
    return np.ma.masked_invalid(values)
