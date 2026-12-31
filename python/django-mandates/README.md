# django-mandates

Qui occupait quel poste, et quand : maires, ministres, élus, dirigeants. Pour Django, avec toutes ses bases de données.

- Chaque mandat garde ses dates, sa source et l'historique de ses corrections.
- Des sources qui se contredisent coexistent ; c'est au lecteur de choisir laquelle croire d'abord.
- La même personne est reconnue d'une source à l'autre.
- Rien n'est propre à un pays : les types de postes sont des lignes choisies par votre projet.

La bibliothèque ne collecte pas de données. Elle ne garde que ce que la fonction rend public : ni date de naissance, ni adresse, ni profession, ni sexe.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-mandates @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-mandates"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
    "django_mandates",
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
from django_mandates.models import Office, Person, Role, Term
from django_temporal_core.models import Source
from django_temporal_core import PartialDate, TemporalRange

mayor = Office.objects.create(
    role=Role.objects.create(key="mayor", name="Maire"),
    subject_kind="town",
    subject_key="springfield",
)
Term.objects.create(
    person=Person.objects.create(name="Ada Stone"),
    office=mayor,
    source=Source.objects.create(
        code="town-hall", name="Archives de la mairie", publisher="Mairie"
    ),
    valid=TemporalRange(date(2014, 4, 1), date(2020, 5, 25)),  # le dernier jour n'est pas compris
)

mayor.terms.as_of(date(2018, 1, 1)).get().person  # Ada Stone
```

Un mandat en cours a `PartialDate.open()` comme fin. Si la fin existe mais n'est pas connue, utilisez `PartialDate.unknown()`.

L'exemple dans [`example/`](example/) décrit une ville fictive selon deux sources. Depuis le dépôt :

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate                # crée aussi le compte admin / admin, réservé au développement
python manage.py demo                   # données d'exemple
python manage.py runserver              # http://localhost:8000
```

## Modèles

| Modèle | Rôle |
|---|---|
| `Person` | Une personne connue pour une fonction publique |
| `IdentifierScheme`, `PersonCode` | Ses identifiants ailleurs, par exemple dans Wikidata. `Person.objects.with_code("wikidata", "Q2042")` la retrouve |
| `Role` | Un type de poste : maire, ministre, député |
| `Office` | Un poste précis. `subject_kind` et `subject_key` désignent ce qui est dirigé, dans une autre application : un territoire, une institution, une société |
| `Source` | Un jeu de données publié, avec son éditeur, son adresse et sa licence |
| `Term` | Une personne à un poste pendant un temps, selon une source. Hérite de `VersionedRecord` : `correct`, `retract`, `as_of` |

Une personne peut occuper plusieurs postes à la fois. `Office.is_shared` dit que plusieurs personnes occupent normalement un poste ensemble, comme un gouvernement ; `Term.title` donne alors le portefeuille de chacune.

Un nouveau pays ou un nouveau type de poste ne change pas la bibliothèque : créez un `Role`, puis des mandats.

## Importer des mandats

`django_mandates.loading.TermLoader("code-de-la-source")` est une destination (`Sink`) pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre. Chaque fait est un `TermFact`. Les personnes et les postes sont créés au besoin ; le rôle, la source et les systèmes d'identifiants doivent exister. Une correction faite à la main n'est jamais écrasée.

**Reconnaître une personne.** Un identifiant commun suffit. Sinon, c'est celle qui a le même nom, au même type de poste, pour le même sujet et au même moment. Un nom seul ne rapproche jamais deux personnes : un maire et un ministre homonymes restent distincts tant qu'aucun identifiant ne les relie. Deux identifiants différents dans le même système désignent toujours deux personnes.

**Quand deux lignes désignent la même personne**, l'une pointe vers l'autre par `same_as`. Rien n'est perdu : videz ce champ dans l'administration pour les séparer. `person.merge_into(other)` fait le rapprochement à la main.

**Une source qui ne liste que les élus actuels** ne dit pas qui est parti. Une personne qui disparaît de la liste a quitté son poste : redites son mandat avec une fin, grâce à `TermFact.from_term(term, valid=...)`. Sinon il serait retiré, comme si elle n'avait jamais été élue.

## Limites de cette version

- Une source ne peut pas donner deux fois la même personne au même poste, avec le même titre, sur des jours certains en commun.
- Rien n'interdit à deux personnes d'occuper en même temps un poste non partagé : les sources se contredisent parfois, et les dates sont parfois incertaines.
- Le nom d'une personne n'est pas historisé.
- Les titres sont dans la langue de la source.

Le schéma lu par d'autres langages est décrit dans le [contrat SQL](https://github.com/worldincontext/worldincontext/tree/main/contracts/mandates).

## Contribuer

```sh
pip install -e ../django-temporal-core -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests utilisent SQLite par défaut ; `DATABASE=postgres` ou `DATABASE=mysql` choisit [une autre base](../dev/README.md). Ils doivent être lancés depuis le dépôt complet, car ils utilisent `python/dev` et `contracts/`.

## Licence

Apache 2.0.
