# django-geography-core

Des territoires dont les noms, les codes, les types, les contours et les relations changent avec le temps, pour GeoDjango et PostGIS.

Un territoire n'est qu'une identité stable. Tout le reste est un fait daté et sourcé, construit sur [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) : on peut donc demander le monde de 1980, et aussi ce que le système croyait savoir de 1980 avant une correction.

La bibliothèque ne suppose ni pays ni niveaux administratifs, et ne tranche aucun désaccord : un contour, un type ou une relation indique toujours la perspective dont il relève.

## Installation

Il faut Python 3.12, Django 6.0 ou 6.1, GDAL, et PostgreSQL avec l'extension PostGIS. Les packages ne sont pas encore sur PyPI, il faut donc installer les deux ensemble :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-geography-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-geography-core"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django.contrib.gis",
    "django_temporal_core",
    "django_geography_core",
]
DATABASES = {"default": {"ENGINE": "django.contrib.gis.db.backends.postgis", ...}}
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui écrit
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

`python manage.py migrate` crée les tables et l'extension PostGIS, si le compte PostgreSQL en a le droit.

## Démarrage

```python
from datetime import date

from django.contrib.gis.geos import GEOSGeometry
from django_geography_core.models import GeometryVersion, Perspective, Territory
from django_temporal_core import PartialDate, TemporalRange

zone = Territory.objects.create(label="Zone de livraison nord")
operations = Perspective.objects.create(key="operations", name="Exploitation")

contour = GeometryVersion.objects.create(
    territory=zone,
    perspective=operations,
    geometry=GEOSGeometry("POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))", srid=4326),
    valid=TemporalRange(date(2015, 1, 1), PartialDate.open()),
    source="Plan de tournées 2015",
)

# La zone s'est agrandie en 2020.
contour.change(
    on=date(2020, 1, 1),
    geometry=GEOSGeometry("POLYGON((0 0, 2 0, 2 1, 0 1, 0 0))", srid=4326),
    source="Plan de tournées 2020",
)

GeometryVersion.objects.as_of(date(2018, 6, 1)).filter(perspective=operations)
```

Pour essayer l'exemple depuis le dépôt :

```sh
(cd .. && docker compose up -d --wait)  # PostgreSQL et PostGIS
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate                # crée aussi le compte admin / admin, réservé au développement
python manage.py demo                   # compare 1980 et 2020, avec des contours dessinés à la main
python manage.py runserver              # http://localhost:8000
```

L'installation de GDAL et les autres détails sont dans [`python/dev`](https://github.com/worldincontext/worldincontext/tree/main/python/dev).

## API publique

| Modèle | Rôle |
|---|---|
| `Territory` | Identité stable (UUID). `label` est un repère pour l'administration, jamais un nom à afficher |
| `TerritoryName` | Nom usuel dans une langue |
| `TerritoryCode` | Code externe dans un `CodeScheme`. Un code peut être réattribué plus tard à un autre territoire |
| `TypeAssignment` | Type (`TerritoryType`) d'un territoire selon une perspective |
| `GeometryVersion` | Contour, ou point, selon une perspective |
| `TerritoryEmblem` | Drapeau ou blason (`EmblemKind`). `image` est la clé d'une `EmblemImage` ; `is_unofficial` signale une proposition ou un usage |
| `EmblemImage` | Petite image prête à afficher, avec son auteur, sa licence et la page de l'original |
| `TerritoryRelation` | Relation orientée `subject` → `object`, de type `RelationType`, selon une perspective |
| `Perspective`, `CodeScheme`, `TerritoryType`, `RelationType` | Vocabulaires fournis par votre projet ; la bibliothèque n'en impose aucun |

Les six modèles de faits héritent de `VersionedRecord` : `correct`, `change`, `retract`, `objects.as_of`, `objects.with_certainty`. Ils exigent une `source`.

- **Hiérarchies multiples :** chaque type de relation forme son propre graphe. Un territoire peut avoir un parent administratif et un autre, économique.
- **Fusion, scission, succession :** ce sont des relations, une par paire de territoires, valides à partir de l'événement. Un successeur est un autre territoire, pas une nouvelle version du précédent.
- **Contours contestés :** enregistrez un contour par perspective. La requête doit toujours nommer la perspective choisie.

### Importer d'une source

`TerritoryLoader` (`django_geography_core.loading`) enregistre des faits (`TerritoryFact`, `ShapeFact`, `NameFact`…) et les révise quand la source change. C'est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre.

- Un territoire garde le même UUID dans toutes les bases où la même source est importée.
- Deux sources qui donnent le même code externe à la même époque, ou juste avant ou après, décrivent le même territoire. Si plusieurs territoires conviennent, rien n'est fusionné. Si deux sources ne se rejoignent que plus tard, parce que l'une a corrigé ses codes, leurs territoires sont réunis au chargement suivant et l'historique est gardé.
- Un fait corrigé à la main n'est jamais écrasé.
- `EmblemImageLoader` enregistre les images des emblèmes. Une image retirée par la source est supprimée ; l'emblème reste, mais n'est plus montré.

`find_takeovers` (`django_geography_core.succession`) déduit des contours quel territoire a repris les terres d'un autre : fusion, scission, absorption. C'est un constat géographique, pas une succession juridique.

Le schéma lu par Rust est décrit dans le [contrat SQL](https://github.com/worldincontext/worldincontext/tree/main/contracts/geography-core).

## Administration et suivi

Tous les modèles enregistrent qui les a créés et modifiés, avec la clé primaire de l'utilisateur seulement ; voir [« Qui a écrit quoi »](../django-temporal-core/README.md#qui-a-écrit-quoi). Dans l'administration, un fait peut être corrigé, changé ou retiré, et son historique consulté. Le bouton **Facts** d'un territoire mène à ses noms, codes, types, contours, emblèmes et relations.

## Erreurs

L'enregistrement lève une `IntegrityError` qui cite la contrainte. L'administration affiche la même erreur dans le formulaire.

Les règles entre versions (les quatre premières lignes) sont vérifiées par Django, sous la forme d'une `ConflictingVersionError` : du SQL direct les contourne. Les autres sont garanties par PostgreSQL.

| Fin du nom de la contrainte | Cause |
|---|---|
| `one_per_view` | Deux contours certains le même jour pour un territoire et une perspective |
| `one_per_language` | Deux noms certains le même jour dans la même langue |
| `one_territory` | Un code désigne deux territoires le même jour |
| `no_duplicate` | Le même type, la même relation ou le même emblème est enregistré deux fois |
| `licensed` | Image d'emblème sans licence |
| `valid_shape` | Géométrie vide ou invalide, par exemple un polygone qui se croise. `MakeValid` peut aider, mais vérifiez le résultat |
| `in_wgs84` | Coordonnées hors longitude/latitude (souvent une projection oubliée) |
| `sourced`, `language`, `not_itself` | Source vide, langue qui n'est pas une étiquette BCP 47 comme `fr`, relation d'un territoire avec lui-même |

Les erreurs liées aux révisions sont celles de `django-temporal-core`.

## Limites de cette version

- Aucune donnée réelle n'est fournie. Les frontières réelles sont importées par le [back-office](../backoffice/).
- Les dates avant l'an 1 ne peuvent pas être enregistrées.
- Il n'y a pas de simplification selon le zoom ni de tuiles vectorielles : `map.sql` renvoie les géométries complètes.
- Il n'y a pas de modèle de couche cartographique (symbologie, légende, zoom).
- Chaque perspective doit être complète : il n'y a pas de repli vers une autre perspective.
- Les cycles dans une hiérarchie ne sont pas détectés, et il n'y a pas de parcours récursif des descendants.
- Les relations spatiales (contient, touche) ne sont pas enregistrées : PostGIS les calcule à partir des contours.
- PostGIS est obligatoire : contrairement à `django-temporal-core`, cette bibliothèque ne vise pas les autres bases de données.
- `correct` et `change` reprennent l'ancienne `source` si vous n'en donnez pas une nouvelle.
- Un contour qui franchit l'antiméridien doit être découpé à ±180°.
- L'administration ne montre un contour enregistré que dans les formulaires de correction et de changement.

## Compatibilité et migrations

Tant que le package est en version 0.x, l'API Python peut changer entre deux versions mineures ; le journal le signale. Les migrations sont fournies. Le contrat SQL est versionné à part (`SCHEMA_CONTRACT_VERSION`).

## Contribuer

```sh
pip install -e ../django-temporal-core -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests demandent un PostgreSQL avec PostGIS et doivent être lancés depuis le dépôt complet, car ils utilisent `python/dev` et les fixtures partagées de `contracts/`.

## Licence

Apache 2.0.
