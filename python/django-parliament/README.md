# django-parliament

Ce que font les parlements, pour Django : qui siège, ce qui est discuté et comment chacun vote. Avec toutes les bases de données de Django.

- Rien n'est propre à un pays : une autre assemblée est une ligne de plus, remplie par une autre source.
- Un scrutin corrigé par sa source est une nouvelle version, avec ses votes. L'ancienne reste lisible.
- Une absence dans la liste des votes n'est jamais présentée comme une abstention.

La bibliothèque ne collecte rien. Elle ne note pas les personnes et ne calcule aucun score.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-parliament @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-parliament"
```

Ajoutez `django_temporal_core` et `django_parliament` à `INSTALLED_APPS`, avec `django_boosted` avant `django.contrib.admin`, puis lancez `python manage.py migrate`.

## Démarrage

```python
from datetime import date

from django_parliament.loading import (
    BallotFact,
    CastVote,
    LegislatureFact,
    ParliamentLoader,
    Person,
)
from django_parliament.models import Chamber
from django_temporal_core.models import Source

Chamber.objects.create(code="council", name="Conseil", place_kind="city", place_key="42")
Source.objects.create(code="minutes", name="Procès-verbaux", publisher="Mairie")

# Avec django-data-bridge, un import rend ces faits et ParliamentLoader est sa destination.
LegislatureFact(chamber="council", code="2026", name="Mandat 2026-2032")
BallotFact(
    chamber="council",
    legislature="2026",
    code="2026-12",
    held_on=date(2026, 12, 1),
    title="Budget 2027",
    outcome="adopted",
    detail="full",
    votes=(CastVote(Person("city-hall", "7", "Ada Martin"), "for"),),
)
```

L'[exemple](example/council/data.py) charge une petite assemblée inventée : `python manage.py demo`.

## Modèles

| Modèle | Contenu |
|---|---|
| `Chamber` | Une assemblée, le lieu qu'elle représente (`place_kind`, `place_key`) et la forme de sa salle (`layout`) |
| `Legislature`, `Group` | La période entre deux renouvellements, et les groupes de cette période |
| `Participant` | Une personne, par son code dans un référentiel (`scheme`, `code`). Ses mandats sont tenus ailleurs |
| `Text`, `TextStep` | Un projet, une proposition, un budget, et chaque étape de son parcours |
| `Sitting`, `AgendaItem`, `Speech` | Une réunion, son ordre du jour et son compte rendu |
| `Declaration`, `Interest` | Les intérêts qu'une personne a déclarés un jour donné |
| `Ballot`, `GroupResult`, `Vote` | Un scrutin, le résultat par groupe et le vote de chacun |

À savoir :

- **`Ballot.detail`** dit quels votes la source a publiés : tous (`full`), seulement ceux qui s'écartent de leur groupe (`dissenters`) ou aucun (`none`). Hors de `full`, une personne absente de la liste a pu voter.
- **`Vote.intended`** est ce qu'une personne a déclaré après coup avoir voulu voter. Le résultat ne change pas.
- **`Sitting.status`** vient de l'ordre du jour. Il ne dit pas que la séance est en cours.
- **`Text.same_as`** relie les fiches que deux chambres tiennent du même texte. `ParliamentLoader` le remplit avec l'adresse de l'autre fiche (`TextFact.same_as`).
- **`TextStep`** de genre `in_force` donne une date d'application. Elle vient souvent d'une autre source que le texte : `StepsFact` l'ajoute à une loi déjà connue, par son numéro. S'il n'y en a pas, la source ne la publie pas : rien n'est deviné.
- **`Declaration`** remplace entièrement la précédente. Elle dit des faits : ce package ne calcule ni note, ni soupçon de partialité.
- Les groupes sont ceux du jour du scrutin.

## Contribuer

```sh
pip install -e ../django-temporal-core -e . --group dev
ruff check . && ruff format --check .
pytest
```

Pour choisir la base de données, voir [`python/dev`](../dev/README.md#choisir-la-base-de-données).

## Licence

Apache 2.0.
