# django-indicators

Des observations statistiques pour Django, avec toutes ses bases de données. Chaque chiffre garde son unité, sa période, sa source, sa méthode et l'historique de ses révisions.

- Un zéro, une valeur absente, une valeur non applicable et une valeur non collectée restent distincts.
- Des sources qui se contredisent coexistent, sans jamais être mélangées.
- Une révision n'efface pas le chiffre publié avant elle.

La bibliothèque ne collecte pas de données et ne fait ni moyenne, ni somme, ni conversion.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI, et [`django-temporal-core`](https://github.com/worldincontext/worldincontext/tree/main/python/django-temporal-core) doit être installé en même temps :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-indicators @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-indicators"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
    "django_indicators",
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
from django_indicators.models import (
    IndicatorDefinition,
    Observation,
    Series,
    Subject,
    Unit,
)
from django_temporal_core.models import Source
from django_temporal_core import TemporalRange

series = Series.objects.create(
    indicator=IndicatorDefinition.objects.create(code="output", name="Pièces produites"),
    subject=Subject.objects.create(kind="machine", key="press-3", label="Presse 3"),
    unit=Unit.objects.create(code="part", name="Pièces"),
    source=Source.objects.create(code="mes", name="Journal d'atelier", publisher="Usine"),
)

figure = Observation.objects.create(series=series, valid=TemporalRange.whole_year(2020), value=1200)
Observation.objects.create(
    series=series, valid=TemporalRange.whole_year(2021), status="not_collected"
)

# La source révise son chiffre.
figure.correct(value=1250)

series.observations.as_of(date(2020, 6, 1)).get().value  # 1250
series.observations.as_of(date(2020, 6, 1), known_at=t)  # ce que le système savait à l'instant t
```

L'exemple dans [`example/`](example/) charge la population de la France en 1980 et en 2020 d'après l'Insee et la Banque mondiale, ainsi qu'un indicateur d'usine fictif. Depuis le dépôt :

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate                # crée aussi le compte admin / admin, réservé au développement
python manage.py demo                   # données d'exemple
python manage.py runserver              # http://localhost:8000
```

## Modèles

| Modèle | Rôle |
|---|---|
| `IndicatorDefinition` | Ce qui est mesuré, et les dimensions selon lesquelles on peut le ventiler |
| `IndicatorDisplay` | Comment montrer l'indicateur à des lecteurs : publié ou non, ordre, thème, nom, unité, décimales, couleurs |
| `Unit` | Unité de mesure |
| `Dimension`, `DimensionValue` | Axe de ventilation (sexe, âge, équipe) et ses valeurs |
| `MethodVersion` | Une version d'une méthode de mesure |
| `Source`, de `django_temporal_core` | Un jeu de données publié, avec son éditeur, son adresse et sa licence |
| `Subject` | Ce que le chiffre décrit : `kind` et `key` désignent un objet d'une autre application |
| `Series` | Indicateur, sujet, source, unité, population et dimensions : des observations qui ne diffèrent que par leur période |
| `Observation` | Un chiffre d'une série. Hérite de `VersionedRecord` : `correct`, `retract`, `as_of`, `published_on` |
| `SeriesComparison` | Le résultat de la comparaison de deux séries, et sa relecture |

`Subject` ne dépend d'aucune application. Pour un territoire, on peut utiliser `kind="territory"` et l'identifiant stable du territoire comme `key`.

`valid` est la période de référence du chiffre. Une population « au 1er janvier 1980 » est valable ce seul jour, une production annuelle toute l'année. `as_of(date(1980, 6, 1))` ne renvoie donc pas la première.

### Affichage

`IndicatorDisplay` se règle sur la page de l'indicateur. La bibliothèque n'affiche rien : une application lit ces réglages, et ne montre que les indicateurs publiés.

`limits` dit où commence chaque couleur. Il est calculé d'après les chiffres de toutes les périodes, pour qu'une couleur garde le même sens d'une date à l'autre, ou saisi à la main avec l'échelle `manual`. Après un import, appelez `indicator.display.refresh_limits()`.

### Statuts

| Statut | Valeur | Sens |
|---|---|---|
| `reported` | présente, zéro compris | Publiée sans réserve |
| `provisional`, `estimated`, `forecast` | présente | Provisoire, estimée ou prévue |
| `missing` | nulle | La source laisse la case vide sans dire pourquoi |
| `not_applicable` | nulle | La question n'a pas de sens pour ce sujet |
| `not_collected` | nulle | Personne n'a mesuré |
| `suppressed` | nulle | Le chiffre existe mais n'est pas diffusé |

La base refuse une valeur nulle sans raison, et une raison d'absence accompagnée d'une valeur. L'absence de ligne a un autre sens encore : ce système n'a rien enregistré.

### Précision des nombres

`value` accepte 26 chiffres avant la virgule et 12 après, et revient tel que publié : `0.10` ne devient pas `0.1`. Un nombre qui ne tient pas est refusé, jamais arrondi. SQLite ne garde que 15 chiffres significatifs, donc la limite y est plus basse : préférez une autre base en production.

Dans `values()` et `values_list()`, `value` a toujours 12 décimales ; `value_decimals` donne le nombre publié.

Le schéma lu par d'autres langages est décrit dans le [contrat SQL](https://github.com/worldincontext/worldincontext/tree/main/contracts/indicators).

## Importer des chiffres

`django_indicators.loading.ObservationLoader("code-de-la-source")` est une destination (`Sink`) pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre. Chaque fait est un `ObservationFact`. Les séries et les sujets sont créés au besoin ; l'indicateur, l'unité et la source doivent exister. Une révision de la source remplace le chiffre en gardant l'ancien dans l'historique, et une correction faite à la main n'est jamais écrasée.

## Comparer deux séries

`django_indicators.comparison.compare_series(reference, other, tolerance=Decimal("0.01"))` cherche les écarts de plus de 1 % entre deux séries du même indicateur et du même sujet. Il ne modifie aucun chiffre.

Une différence de périmètre n'est pas un écart. Si l'unité, la population ou la ventilation diffèrent, ou si aucune période n'est exactement la même, le résultat est `not_comparable`, avec la raison.

Si la documentation des deux sources montre qu'elles comptent la même population avec d'autres mots, déclarez-le : `same_population=SamePopulation(reason="…")`. `since` écarte les années où le périmètre différait, et `mean_of_januaries` compare la moyenne de deux 1er janvier consécutifs au chiffre de l'année. La raison est écrite au début du résultat.

C'est à l'application de choisir les séries à comparer et d'enregistrer le résultat dans `SeriesComparison`, que l'administration affiche et permet de marquer comme relu.

## Administration et suivi

Tous les modèles enregistrent qui les a créés et modifiés, avec la clé primaire de l'utilisateur seulement ; voir [« Qui a écrit quoi »](../django-temporal-core/README.md#qui-a-écrit-quoi). Dans l'administration, un chiffre peut être corrigé ou retiré, et son historique consulté. Des boutons mènent d'un indicateur, d'un sujet ou d'une source à ses séries, puis d'une série à ses chiffres.

## Erreurs

| Erreur | Cause | Que faire |
|---|---|---|
| `IntegrityError` sur `…_value_status` | Le statut ne correspond pas à la présence d'une valeur | Choisir le statut qui convient |
| `ConflictingVersionError` sur `…_one_per_period` | La série a déjà un chiffre pour cette période | Utiliser `correct()` sur l'observation existante |
| `ValidationError` sur `dimensions` | Dimension ou valeur non déclarée pour l'indicateur | La déclarer, ou corriger le code |
| `ImmutableHistoryError` | Modification directe d'une série ou d'une observation | Créer une autre série, ou utiliser `correct()` |
| `TypeError` sur une valeur `float` | Un flottant ajouterait des chiffres non publiés | Passer un `Decimal` ou une chaîne |
| `ValidationError` sur une valeur | Trop de chiffres pour être gardés exactement | Vérifier le nombre, ou quitter SQLite |

Les autres erreurs temporelles sont décrites dans `django-temporal-core`.

## Limites de cette version

- Pas d'agrégation, de conversion d'unités ou de monnaie, et `compare_series` ne regarde ni la méthode, ni le sens du texte de `population` : une équivalence se déclare avec `SamePopulation`.
- `population` est un texte libre : deux formulations différentes donnent deux séries.
- Les dimensions d'une série sont du JSON vérifié par `save()`. `bulk_create` est donc refusé pour les séries. `update` et le SQL direct contournent cette vérification et l'immuabilité des séries.
- Rien n'interdit deux périodes qui se chevauchent dans une série, par exemple un mois et son année.
- Les définitions, méthodes et sources ne sont pas historisées. Si une méthode change, créez une autre `MethodVersion`.
- Les libellés n'existent que dans une langue.

## Compatibilité et migrations

Tant que le package est en version 0.x, l'API Python peut changer entre deux versions mineures ; le journal le signale. Le package fournit ses migrations. Le contrat SQL est versionné à part (`SCHEMA_CONTRACT_VERSION`).

## Contribuer

```sh
pip install -e ../django-temporal-core -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests utilisent SQLite par défaut ; `DATABASE=postgres` ou `DATABASE=mysql` choisit [une autre base](../dev/README.md). Ils doivent être lancés depuis le dépôt complet, car ils utilisent `python/dev` et `contracts/`.

## Licence

Apache 2.0.
