# django-events

Ce qui s'est passé, quand et où : épidémies, guerres, traités, catastrophes. Pour Django, avec toutes ses bases de données.

- Chaque événement garde ses dates, aussi précises que la source le permet, sa source et l'historique de ses corrections.
- Un même événement peut toucher plusieurs lieux, d'une ville à un pays.
- Un nombre de morts inconnu reste inconnu : il n'est jamais remplacé par zéro.
- Rien n'est propre à un pays ni à un type d'événement : les catégories sont des lignes choisies par votre projet.

La bibliothèque ne collecte pas de données.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-events @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-events"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
    "django_events",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui écrit
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

Lancez ensuite `python manage.py migrate`.

## Démarrage

```python
from datetime import date
from django_events.models import Category, Event
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Place, Source

Place.objects.create(scheme="wikidata", code="Q84", name="Londres")
Event.objects.create(
    source=Source.objects.create(code="archives", name="Archives", publisher="Mairie"),
    category=Category.objects.create(code="epidemic", name="Épidémie"),
    title="Peste",
    location="London",  # dans les mots de la source
    places=[{"scheme": "wikidata", "code": "Q84"}],
    deaths=75000,
    # Les années sont connues, pas les jours.
    valid=TemporalRange(
        PartialDate.year(1665), PartialDate.between(date(1666, 1, 2), date(1667, 1, 1))
    ),
)
```

L'exemple dans [`example/`](example/) décrit des événements inventés. Depuis le dépôt :

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate                # crée aussi le compte admin / admin, réservé au développement
python manage.py demo                   # données d'exemple
python manage.py runserver              # http://localhost:8000
```

## Modèles

| Modèle | Rôle |
|---|---|
| `Category` | Un type d'événement : épidémie, guerre, traité, séisme |
| `Place`, de `django_temporal_core` | Un lieu, connu par son code dans un registre, avec un point pour le montrer et sa surface |
| `Source`, de `django_temporal_core` | Un jeu de données publié, avec son éditeur, son adresse et sa licence |
| `Event` | Ce qu'une source dit d'un événement. Hérite de `VersionedRecord` : `correct`, `retract`, `as_of` |

`Event.location` garde les mots de la source, et `Event.places` les lieux que vous y avez reconnus. Si vous n'en reconnaissez qu'une partie, le lecteur a toujours le texte entier.

`Event.part_of` liste les codes des événements plus larges de la même source, comme la guerre d'une bataille.

`Event.deaths` compte tout l'événement, jamais chaque lieu. `Event.deaths_below` sert quand la source dit seulement « moins de 10 000 ».

## Importer des événements

`django_events.loading.EventLoader("code-de-la-source")` est une destination (`Sink`) pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre. Chaque fait est un `EventFact`. La source et la catégorie doivent exister ; un lieu inconnu est créé sans nom ni point. `django_temporal_core.places.PlaceLoader` donne ensuite à chaque lieu son nom, son point et sa surface. Une correction faite à la main n'est jamais écrasée.

## Limites de cette version

- Deux sources qui décrivent le même événement donnent deux événements : rien ne les rapproche.
- Les titres sont dans une seule langue.
- Seuls les morts sont comptés, pas les malades ni les blessés.

Le schéma lu par d'autres langages est décrit dans le [contrat SQL](https://github.com/worldincontext/worldincontext/tree/main/contracts/events).

## Contribuer

```sh
pip install -e ../django-temporal-core -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests utilisent SQLite par défaut ; `DATABASE=postgres` ou `DATABASE=mysql` choisit [une autre base](../dev/README.md). Ils doivent être lancés depuis le dépôt complet, car ils utilisent `python/dev`.

## Licence

Apache 2.0.
