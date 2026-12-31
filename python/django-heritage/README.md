# django-heritage

Le patrimoine pour Django, avec toutes ses bases de données : sites classés, monuments, et la période où chacun existait ou était protégé. Chaque site garde sa source et l'historique de ses corrections.

- Une date de construction et une date de protection ne sont jamais confondues.
- Un siècle reste un siècle : aucune date n'est rendue plus précise que dans la source.
- Une nouvelle liste ou un nouveau pays n'ajoute que des données : ni modèle, ni migration.

La bibliothèque ne collecte pas de données.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-heritage @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-heritage"
```

Ajoutez `django_temporal_core` et `django_heritage` à `INSTALLED_APPS`, avec `django_boosted` avant `django.contrib.admin`, puis lancez `python manage.py migrate`.

## Démarrage

```python
from django_heritage.models import Kind, Site, Start
from django_temporal_core.models import Source
from django_temporal_core import PartialDate, TemporalRange

castle = Site.objects.create(
    source=Source.objects.create(code="inventory", name="Inventaire", publisher="État"),
    kind=Kind.objects.create(code="monument", name="Monuments"),
    name="Château d'Exemple",
    starts_when=Start.BUILT,
    built="XIIe siècle",
    valid=TemporalRange(PartialDate.century(12), PartialDate.open()),
)
castle.correct(name="Château-Vieux d'Exemple")  # l'ancien nom reste dans l'historique
```

Quand la construction n'est pas datée, `starts_when=Start.LISTED` fait commencer la période à la protection.

## Importer une source

`SiteLoader("inventory")` est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre : il enregistre des `SiteFact`, révise ceux qui changent et retire ceux qui disparaissent. Une correction faite à la main n'est jamais écrasée.

## Lire depuis un autre langage

Les tables et les requêtes de référence sont décrites dans le [contrat SQL](../../contracts/heritage/README.md).

## Développement

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate    # SQLite par défaut ; DATABASE=postgres ou mysql
python manage.py demo
pytest
```

## Licence

Apache 2.0.
