# django-public-works

Des travaux publics pour Django, avec toutes ses bases de données : ce qui est construit ou aidé, pour quel montant, où et quand. Du rond-point à la ligne de métro, chaque ligne garde sa source et l'historique de ses corrections.

- Un coût prévu, un marché signé, un coût final et une subvention restent distincts.
- Ce que la source ne donne pas reste absent : ni zéro, ni estimation.
- Les travaux, les autres achats publics et les subventions ne se mélangent pas : chaque ligne a sa `nature`.
- Un lieu dit à quelle précision il est connu : une adresse, une commune, un département.
- Un nouveau pays, un nouveau type de montant ou une nouvelle classification n'ajoute que des données : ni modèle, ni migration.

La bibliothèque ne collecte pas de données, ne convertit pas les monnaies et n'additionne rien.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-public-works @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-public-works"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
    "django_public_works",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui écrit
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

Lancez ensuite `python manage.py migrate`.

## Démarrage

```python
from decimal import Decimal

from django_public_works.amounts import Amount, as_json
from django_public_works.models import AmountKind, Work
from django_temporal_core.models import Place, Source
from django_temporal_core import TemporalRange

AmountKind.objects.create(code="planned_cost", name="Coût prévu", is_cost=True)
work = Work.objects.create(
    source=Source.objects.create(code="grants", name="Projets aidés", publisher="État"),
    title="Création d'un rond-point",
    valid=TemporalRange.whole_year(2025),
    place=Place.objects.create(scheme="insee-commune", code="25318", level="municipality"),
    amounts=as_json(
        [Amount(kind="planned_cost", value=Decimal("271336"), currency="EUR", with_tax=False)]
    ),
)
work.correct(title="Création d'un giratoire")  # l'ancien titre reste dans l'historique
```

`title_search` contient le titre en minuscules, sans accents ni ponctuation. Pour chercher, passez les mots par `django_public_works.text.searchable`.

## Importer une source

`WorkLoader` et `django_temporal_core.places.PlaceLoader` sont des destinations pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre :

- `WorkLoader("grants", Nature.GRANTS)` enregistre des `WorkFact`, révise ceux qui changent et retire ceux qui disparaissent. Une correction faite à la main n'est jamais écrasée. `AwardedWorkFact` y ajoute les entreprises retenues.
- `PlaceLoader()` donne un nom et un point aux lieux, à partir de `PlaceFact`. Il peut passer avant ou après les travaux : un lieu inconnu est créé sans point.

Pour un nouveau pays, choisissez un `scheme` pour ses lieux, tel que `insee-commune`, et déclarez les `AmountKind` que sa source donne.

## Lire depuis un autre langage

Les tables et les requêtes de référence sont décrites dans le [contrat SQL](../../contracts/public-works/README.md).

## Développement

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate    # SQLite par défaut ; DATABASE=postgres ou mysql
python manage.py demo
pytest
```

## Licence

Apache 2.0.
