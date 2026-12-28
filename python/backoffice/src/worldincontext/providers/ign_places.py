"""The town halls of France, to place what is only known by its municipality."""

import hashlib
import json
import tempfile
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

from data_bridge import DataProvider, DownloadError, Fact, Rejection, download
from django_public_works.loading import PlaceFact

COMMUNE = "insee-commune"
DEPARTMENT = "insee-departement"

#: To change for the next edition. The one named LATEST changes its columns without notice.
_YEAR = 2026
_EDITION = f"ADMINEXPRESS-COG-CARTO-PE.{_YEAR}"
#: Layer, scheme, level, and whether its points are drawn. When two layers have a code, the first
#: one is right: a former municipality can keep the code of the one that replaced it.
_LAYERS = (
    ("chef_lieu_de_commune", COMMUNE, "municipality", True),
    ("chef_lieu_de_commune_associee_ou_deleguee", COMMUNE, "municipality", True),
    # Without a point: the works of a department are not in its main town.
    ("departement", DEPARTMENT, "department", False),
    # The two departments of Alsace act as one. The other rows repeat the departments.
    ("collectivite_territoriale", DEPARTMENT, "department", False),
)
_ALSACE = "6AE"
_PAGE = 5000  # The most that the service gives at once.


class IgnPlacesProvider(DataProvider):
    """Municipalities, with the point of their town hall, and departments, by Insee code."""

    name = "ign_places"
    display_name = "IGN, ADMIN EXPRESS, chefs-lieux"
    site_url = "https://cartes.gouv.fr/"
    documentation_url = "https://www.data.gouv.fr/datasets/admin-express/"
    publisher = "Institut national de l'information géographique et forestière (IGN)"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_version = f"COG CARTO PE {_YEAR}"
    dataset_url = "https://data.geopf.fr/wfs/ows"
    citation = "IGN, ADMIN EXPRESS COG CARTO PE, Licence Ouverte 2.0"

    def fetch(self, dataset, path):
        layers = {
            layer: sorted(features_of(dataset.url, layer, with_point))
            for layer, _, _, with_point in _LAYERS
        }
        content = json.dumps(layers, ensure_ascii=False).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        layers = json.loads(path.read_bytes())
        seen = set()
        for layer, scheme, level, _ in _LAYERS:
            for code, name, point in layers[layer]:
                key = f"{scheme}/{code}"
                if key in seen or (layer == "collectivite_territoriale" and code != _ALSACE):
                    continue
                seen.add(key)
                if not name:
                    yield Rejection(key, "The register has no name for this code.")
                    continue
                longitude, latitude = map(Decimal, point) if point else (None, None)
                yield Fact(
                    key,
                    PlaceFact(
                        scheme=scheme,
                        code=code,
                        level=level,
                        name=name,
                        latitude=latitude,
                        longitude=longitude,
                        citation=self.citation,
                    ),
                )


def features_of(url, layer, with_point, column="nom_officiel"):
    """Code, name, or another column, and point of each feature.

    The rest changes from one answer to the next.
    """
    found, total = [], 1
    with tempfile.TemporaryDirectory() as folder:
        answer = Path(folder) / "answer"
        while len(found) < total:
            query = {
                "SERVICE": "WFS",
                "VERSION": "2.0.0",
                "REQUEST": "GetFeature",
                "TYPENAMES": f"{_EDITION}:{layer}",
                "SRSNAME": "EPSG:4326",
                "OUTPUTFORMAT": "application/json",
                "SORTBY": "code_insee",
                "COUNT": _PAGE,
                "STARTINDEX": len(found),
            }
            if not with_point:
                query["PROPERTYNAME"] = f"code_insee,{column}"  # Not their heavy outlines.
            download(f"{url}?{urlencode(query)}", answer)
            page = json.loads(answer.read_bytes())
            total = page["numberMatched"]
            if not page["features"]:
                raise DownloadError(f"{layer}: {len(found)} features out of {total}.")
            for feature in page["features"]:
                properties = feature["properties"]
                point = None
                if with_point:
                    point = [f"{value:.6f}" for value in feature["geometry"]["coordinates"]]
                found.append([properties["code_insee"], properties[column], point])
    return found
