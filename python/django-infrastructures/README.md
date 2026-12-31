# django-infrastructures

Les routes, le rail, les ports, les aéroports, les centrales et les câbles, pour GeoDjango et PostGIS. Chaque ligne garde sa source et l'historique de ses corrections.

- Une infrastructure est un point ou un tracé. C'est son type qui le dit.
- Beaucoup de sources disent seulement qu'elle est là, sans date d'ouverture : ce manque est enregistré, jamais comblé.
- Ce que la source ne donne pas, comme une puissance, reste absent : ni zéro, ni estimation.
- Un nouveau type n'ajoute que des données : ni modèle, ni migration.

La bibliothèque ne collecte pas de données et n'additionne rien.

## Installation

Il faut Python 3.12, Django 6.0 ou 6.1, GDAL et PostGIS. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-infrastructures @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-infrastructures"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    "django.contrib.gis",
    # ...
    "django_temporal_core",
    "django_infrastructures",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui écrit
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

Lancez ensuite `python manage.py migrate`.

## Démarrage

```python
from django.contrib.gis.geos import Point
from django_infrastructures.models import Category, Infrastructure, Kind
from django_temporal_core.models import Source
from django_temporal_core import PartialDate, TemporalRange

plants = Kind.objects.create(
    code="power-plants", name="Centrales électriques", is_line=False, unit="MW"
)
dam = Infrastructure.objects.create(
    source=Source.objects.create(code="atlas", name="Atlas", publisher="État"),
    category=Category.objects.create(kind=plants, code="hydro", name="Hydraulique"),
    name="Barrage du Lac",
    shape=Point(2.5, 48.5, srid=4326),
    size=120,
    valid=TemporalRange(PartialDate.year(1935), PartialDate.open()),
)
dam.correct(size=125)  # l'ancienne puissance reste dans l'historique
```

Sans date d'ouverture, donnez `PartialDate.unknown()` comme début, et dans `seen_on` un jour où la source dit que l'infrastructure existe. Il ne faut pas la montrer avant.

## Importer une source

`InfrastructureLoader("atlas")` est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre. Il enregistre des `InfrastructureFact`, révise ceux qui changent et retire ceux qui disparaissent. La source, les types et les catégories doivent exister. Une correction faite à la main n'est jamais écrasée.

## Lire depuis un autre langage

Les tables sont décrites dans le [contrat SQL](../../contracts/infrastructures/README.md).

## Développement

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate    # demande PostGIS : voir python/dev
python manage.py demo
pytest
```

## Licence

Apache 2.0.
