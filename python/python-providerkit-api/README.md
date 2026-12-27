# python-providerkit-api

Une extension de [ProviderKit](https://pypi.org/project/providerkit/) : des providers d'API web décrits par des données, sans code.

La bibliothèque ne connaît ni Django ni les données transportées. Pour décrire une API dans l'administration de Django, voir [`django-providerkit-api`](../django-providerkit-api/).

## Installation

Il faut Python 3.12. Le package n'est pas encore sur PyPI :

```sh
pip install "python-providerkit-api @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/python-providerkit-api"
```

## Démarrage

```python
from pathlib import Path

from providerkit_api import ApiProvider, Record

provider = ApiProvider(
    name="world_bank_population",
    display_name="Banque mondiale, population",
    config={
        "url": "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL",
        "params": {"format": "json"},
        "pagination": {
            "kind": "page",
            "param": "page",
            "total": "0.pages",
            "size_param": "per_page",
            "size": 10000,
        },
        "records": "1",
        "fields": {
            "country": {"path": "countryiso3code"},
            "year": {"path": "date", "type": "integer"},
            "value": {"path": "value", "type": "decimal"},
        },
        "rules": [{"path": "value", "test": "filled"}],
    },
)

provider.try_out().items  # quelques enregistrements de la première réponse
provider.fetch(Path("answer"))  # écrit les réponses telles quelles, renvoie leur SHA-256
for item in provider.read(Path("answer")):
    if isinstance(item, Record):
        print(item.values)  # {"country": "FRA", "year": 2024, "value": Decimal("…")}
    else:
        print(item.reason)  # ce qui empêche de lire cet enregistrement
```

ProviderKit charge aussi cette description depuis un fichier JSON : `{"class": "providerkit_api.ApiProvider", "kwargs": {"name": …, "display_name": …}, "config": {…}}`.

## Description d'une API

| Entrée | Contenu |
|---|---|
| `url`, `params`, `headers` | La requête `GET`, en `https` |
| `auth` | `kind` : `none`, `query`, `header`, `bearer` ou `basic` ; `name` : le paramètre ou l'en-tête |
| `format` | `json`, `csv` (avec `delimiter` et `encoding`) ou `xml` |
| `records` | Le chemin des enregistrements dans la réponse ; vide si la réponse est la liste elle-même |
| `pagination` | `kind` : `none`, `page`, `offset`, `cursor` ou `next` ; `param`, `start`, `size_param`, `size` ; `path` : où lire le curseur ou l'adresse suivante ; `total` : où lire le nombre de pages, ou d'enregistrements avec `offset` |
| `pause` | Secondes entre deux requêtes |
| `fields` | Pour chaque champ : `path` ou `constant` ; `type` : `text`, `integer`, `decimal` ou `date` ; `choices`, `date_format`, `decimal_mark`, `multiplier`, `decimals` (arrondi), `required` |
| `rules` | Conditions pour garder un enregistrement : `path`, `test` (`filled`, `empty`, `equals`, `differs`, `one_of`), `value`, et `otherwise` : `skip` l'ignore, `reject` le signale |

Un chemin est une suite de clés, ou de positions dans une liste :

| Chemin | Lit |
|---|---|
| `country.value` | `value` dans `country` |
| `names.0` | Le premier de la liste `names` |
| `@OBS_VALUE` | Un attribut XML (`#text` : le texte à côté d'attributs) |
| `../@LAST_UPDATE` | Dans l'objet qui contient l'enregistrement |
| `/0.lastupdated` | Depuis le début de la réponse |

Dans `records`, les listes rencontrées en chemin sont toutes parcourues : `Series.Obs` donne les `Obs` de toutes les `Series`.

## Sécurité

- **Adresse.** Seules les adresses `https` de l'internet public sont interrogées. L'adresse IP vérifiée est celle qui est contactée, et chaque redirection est vérifiée. `trusted_hosts` autorise des exceptions. Derrière un proxy HTTP, c'est le proxy qui trouve l'adresse : ses propres règles doivent aussi interdire le réseau interne.
- **Clé.** Elle se donne à part, dans `secret`, et ne figure ni dans la description, ni dans `address`, ni dans les erreurs. Elle n'est jamais envoyée à un autre site. Pour `basic`, écrivez `utilisateur:motdepasse`.
- **Champs.** Un chemin ne fait que chercher une clé dans les données. Rien n'est exécuté.

## Limites de cette version

- Requêtes `GET` seulement, sans OAuth.
- Une réponse tient en mémoire, jusqu'à 200 Mo.
- Pas de classeur Excel, d'archive ZIP, de tableau avec une colonne par année, ni de JSON-stat. Pour Eurostat, demandez le format `SDMX-CSV`.
- Une source à chercher dans une page web, ou à assembler depuis plusieurs adresses, demande un provider écrit en Python.

## Contribuer

```sh
pip install -e . --group dev
ruff check . && ruff format --check .
pytest
```

## Licence

MIT, comme ProviderKit.
