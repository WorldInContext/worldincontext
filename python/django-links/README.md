# django-links

Des liens datés entre deux parties pour Django, avec toutes ses bases de données : un pays membre d'une alliance, une sanction, des ventes, une aide, des réfugiés. Chaque ligne garde sa source et l'historique de ses corrections.

- Un lien a un sens : de l'origine vers la destination. Il se lit des deux côtés.
- Il a une valeur, comme un montant, ou aucune, comme une adhésion. C'est son type qui le dit.
- Des sources qui se contredisent coexistent, sans jamais être mélangées.
- Un nouveau type de lien n'ajoute que des données : ni modèle, ni migration.

La bibliothèque ne collecte pas de données et n'additionne rien.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-links @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-links"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
    "django_links",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui écrit
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

Lancez ensuite `python manage.py migrate`.

## Démarrage

```python
from django_links.models import Kind, Link, Party
from django_temporal_core.models import Source
from django_temporal_core import TemporalRange

sale = Link.objects.create(
    source=Source.objects.create(code="customs", name="Douanes", publisher="État"),
    kind=Kind.objects.create(
        code="exports", name="Exporte vers", reverse_name="Importe de", unit="USD"
    ),
    origin=Party.objects.create(kind="country", key="north", label="Nord"),
    destination=Party.objects.create(kind="country", key="south", label="Sud"),
    valid=TemporalRange.whole_year(2024),
    value=1200,
)
sale.correct(value=1250)  # l'ancienne valeur reste dans l'historique
```

`Party` ne dépend d'aucune application : `kind` et `key` désignent un objet d'une autre. Une alliance est aussi une partie : chaque membre a un lien vers elle, plutôt qu'un lien vers chacun des autres.

Avec une valeur, seuls les liens de la dernière période connue se lisent ensemble. Pour un type `keeps_each_last=True`, comme la fortune d'une personne, chaque lien garde sa propre dernière valeur.

`value` est un nombre entier dans l'unité du type. Il est nul exactement quand le type n'a pas d'unité.

## Importer une source

`LinkLoader("customs")` est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre. Il enregistre des `LinkFact`, révise ceux qui changent et retire ceux qui disparaissent. Les parties sont créées au besoin ; les types et la source doivent exister. Une correction faite à la main n'est jamais écrasée.

## Lire depuis un autre langage

Les tables et la requête de référence sont décrites dans le [contrat SQL](../../contracts/links/README.md).

## Développement

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate    # SQLite par défaut ; DATABASE=postgres ou mysql
python manage.py demo
pytest
```

## Licence

Apache 2.0.
