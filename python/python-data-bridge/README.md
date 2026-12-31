# python-data-bridge

Télécharger un jeu de données publié, vérifier que c'est le bon fichier, et savoir ce qui a changé depuis la dernière fois.

La bibliothèque ne connaît ni Django ni les données transportées : un catalogue de produits, des capteurs ou des frontières conviennent. Les fournisseurs reposent sur [ProviderKit](https://pypi.org/project/providerkit/). Pour enregistrer le résultat dans Django, voir [`django-data-bridge`](../django-data-bridge/).

## Installation

Il faut Python 3.12. Le package n'est pas encore sur PyPI :

```sh
pip install "python-data-bridge @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/python-data-bridge"
```

## Démarrage

```python
import csv
from pathlib import Path

from data_bridge import DataProvider, Fact, Rejection, compare


class PricesProvider(DataProvider):
    name = "prices"
    display_name = "Prix publics"
    publisher = "Exemple"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_version = "2026-01"
    dataset_url = "https://example.org/prices-2026-01.csv"
    dataset_sha256 = "…"

    def read(self, path):
        with path.open(newline="") as file:
            for row in csv.DictReader(file):
                if row["price"]:
                    yield Fact(row["id"], {"price": row["price"]})
                else:
                    yield Rejection(row["id"], "Prix absent.")


provider = PricesProvider()
dataset = provider.describe()
path = Path("prices.csv")
provider.fetch(dataset, path)

changes = compare(known={}, items=provider.read(path))
changes.created  # {"42": {"price": "3.50"}}
changes.fingerprints  # à garder, et à redonner dans `known` la prochaine fois
```

## API publique

| Nom | Rôle |
|---|---|
| `DataProvider` | Une source : version, adresse, licence, citation, et comment lire son fichier |
| `DataProvider.fetch` | Écrit le fichier avec `download`. À redéfinir pour une API interrogée en plusieurs requêtes : écrivez toutes les réponses dans un seul fichier |
| `download` | Écrit un fichier et renvoie son SHA-256. Réessaie après une panne réseau, une erreur du serveur ou une limite de débit |
| `RemoteFile` | Ouvre un gros fichier sans tout télécharger : `zipfile.ZipFile(RemoteFile(url))` ne demande que les documents lus. Le serveur doit savoir envoyer une partie d'un fichier. Avec `block=None`, chaque lecture est une seule demande, pour les lecteurs qui demandent de grandes parties |
| `read_geojson` | Lit un GeoJSON objet par objet, compressé en ZIP ou non |
| `Fact`, `Rejection` | Ce que dit la source, et ce qu'on ne peut pas en utiliser |
| `compare` | Trie les faits : créés, modifiés, retirés, inchangés, refusés |
| `fingerprint` | L'empreinte d'un contenu |

- La `key` d'un fait doit rester la même d'une version de la source à l'autre.
- Un fait refusé n'est jamais considéré comme retiré : la dernière version valide reste en place.
- Dans une dataclass, `field(metadata={"fingerprint": False})` exclut un champ de l'empreinte. C'est utile pour une citation qui contient la version de la source.

L'adresse, la version et l'empreinte se configurent comme toute valeur ProviderKit, par exemple `DATA_BRIDGE_PRICES_URL`. Une autre adresse désactive l'empreinte d'origine : donnez aussi `DATA_BRIDGE_PRICES_SHA256`.

## Réglages obligatoires

Une source qui demande une clé, ou un contact, le dit dans `required_settings`, avec le nom des variables d'environnement. `get_missing_settings()` renvoie celles qui manquent.

## Erreurs

`DownloadError` a deux cas particuliers :

- `SourceUnavailable` : la source ne marche pas pour le moment. C'est aussi le cas quand une page web arrive à la place d'un fichier de données (`.zip`, `.csv`, `.json`…), comme pendant une maintenance ;
- `SourceRefused` : elle répond, mais refuse l'accès (401, 403…).

`find_cause(error)` retrouve ce cas derrière une autre erreur, par exemple celle d'un fournisseur qui utilise `requests` directement.

## Limites de cette version

- Une source aboutit à un seul fichier. Une API paginée demande de redéfinir `fetch` ; il n'y a ni curseur, ni flux continu.
- `compare` garde en mémoire tous les faits créés ou modifiés.
- N'appelez pas `read` avec `call_service` : ProviderKit garde les résultats, et un générateur ne se lit qu'une fois.

## Contribuer

```sh
pip install -e . --group dev
ruff check . && ruff format --check .
pytest
```

## Licence

Apache 2.0.
