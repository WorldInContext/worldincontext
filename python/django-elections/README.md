# django-elections

Des élections et des référendums pour Django, avec toutes ses bases de données : qui se présentait, qui a voté, et le résultat dans chaque lieu, du pays à la commune. Chaque résultat garde sa source et l'historique de ses corrections.

- Un tour est un scrutin, un référendum aussi : les deux ont des choix et des résultats.
- Ce que la source ne donne pas reste absent : ni zéro, ni estimation.
- Un parti et sa couleur se changent à un seul endroit, dans l'administration.
- Un nouveau pays ou un nouveau type d'élection n'ajoute que des données : ni modèle, ni migration.

La bibliothèque ne collecte pas de données, ne calcule pas de sièges et ne dit pas qui est élu.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-elections @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-elections"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
    "django_elections",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui écrit
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

Lancez ensuite `python manage.py migrate`.

## Modèle

| Modèle | Rôle |
|---|---|
| `Election` | Un tour, ou un référendum : son jour, son type, le lieu qui vote |
| `Choice` | Ce pour quoi on peut voter : une personne, une liste, un parti, une réponse |
| `Affiliation` | Un parti ou une étiquette, avec sa couleur, partagés par tous les scrutins |
| `Result` | Une version du résultat dans un lieu : inscrits, votants, exprimés, et les voix de chaque choix |
| `Source` | Le jeu de données à citer |

`place_kind` et `place_key` désignent un lieu d'une autre application, que ce package ne connaît pas.

## Importer une source

`ElectionLoader("ma-source")` est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre. Elle enregistre des `ElectionFact`, avec leurs choix, puis des `ResultFact`. Elle révise ceux qui changent et retire ceux qui disparaissent. Une correction faite à la main n'est jamais écrasée. Voir [l'exemple](example/ballot/data.py).

## Lire depuis un autre langage

Les tables et les requêtes de référence sont décrites dans le [contrat SQL](../../contracts/elections/README.md).

## Développement

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate    # SQLite par défaut ; DATABASE=postgres ou mysql
python manage.py demo
pytest
```

## Licence

Apache 2.0.
