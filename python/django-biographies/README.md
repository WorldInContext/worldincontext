# django-biographies

Les personnalités et leur parcours pour Django, avec toutes ses bases de données : scientifiques, artistes, écrivains… et les étapes de leur vie, chacune avec sa date, son lieu et sa source. L'historique des corrections est gardé.

- Naître, étudier et travailler quelque part sont trois étapes : aucune ne fait à elle seule le pays d'une personne.
- Une date inconnue reste inconnue, et un siècle reste un siècle.
- Un nouveau domaine ou une nouvelle source n'ajoute que des données : ni modèle, ni migration.

La bibliothèque ne collecte pas de données. Elle est faite pour des personnes déjà très connues : n'y mettez ni adresse, ni religion, ni santé. Pour les fonctions publiques, voir [`django-mandates`](../django-mandates/).

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-biographies @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-biographies"
```

Ajoutez `django_temporal_core` et `django_biographies` à `INSTALLED_APPS`, avec `django_boosted` avant `django.contrib.admin`, puis lancez `python manage.py migrate`.

## Démarrage

```python
from datetime import date

from django_biographies.models import Domain, Person, Step, StepKind
from django_temporal_core.models import Source
from django_temporal_core import PartialDate, TemporalRange

source = Source.objects.create(code="dictionary", name="Dictionnaire", publisher="Académie")
Domain.objects.create(code="sciences", name="Sciences")
Person.objects.create(
    source=source,
    code="ada",
    name="Ada Exemple",
    domains=["sciences"],
    born="1815",
    died="1852",
    valid=TemporalRange(PartialDate.year(1815), date(1852, 11, 28)),
)
Step.objects.create(
    source=source,
    person="ada",
    kind=StepKind.STUDY,
    title="Université d'Exemple",
    valid=TemporalRange(PartialDate.year(1833), PartialDate.unknown()),
)
```

`Step.person` est le code de la personne, pas une clé étrangère : une autre source peut ajouter des étapes à quelqu'un qu'elle ne décrit pas.

`Creation` enregistre une découverte ou une œuvre : ses auteurs, sa date et son lieu. `place_kind` dit ce qu'est ce lieu : là où elle a été faite (`made`), là où elle se trouve (`site`), le musée qui la garde (`kept`) ou seulement son pays d'origine (`country`). Ses auteurs peuvent manquer parmi les personnes.

## Importer une source

`BiographyLoader("dictionary")` est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre : il enregistre des `PersonFact`, des `StepFact` et des `CreationFact`, révise ceux qui changent et retire ceux qui disparaissent. Une correction faite à la main n'est jamais écrasée.

## Lire depuis un autre langage

Les tables et les requêtes de référence sont décrites dans le [contrat SQL](../../contracts/biographies/README.md).

## Développement

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate    # SQLite par défaut ; DATABASE=postgres ou mysql
python manage.py demo
pytest
```

## Licence

Apache 2.0.
