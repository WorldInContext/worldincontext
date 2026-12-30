# django-data-coverage

Pour Django, avec toutes ses bases de données : quelles données sont réellement disponibles, et ce qu'elles permettent d'ouvrir.

Un pays visible sur une carte n'a pas forcément de fiche. Cette bibliothèque répond à la question « pour ce sujet, ce domaine et cette date, que peut-on ouvrir ? ». Le sujet peut être un territoire, un document ou un capteur.

- Seules des données publiées ouvrent quelque chose. Une source annoncée ou une collecte en cours ne suffit pas.
- Sans règle explicite, rien ne s'ouvre.
- Les données réservées à un public n'apparaissent pas aux autres.

La bibliothèque ne collecte rien et ne contient pas les données elles-mêmes.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-data-coverage @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-data-coverage"
```

```python
INSTALLED_APPS = [
    # ...
    "django_boosted",
    "django_data_coverage",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui modifie les règles
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

Lancez ensuite `python manage.py migrate`.

## Démarrage

```python
from datetime import date
from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset
from django_data_coverage.resolver import resolve

# La règle : une donnée publiée au niveau du pays ouvre la fiche.
CoveragePolicy.objects.create(domain="population", capability="open_profile", granularity="country")

# Après chaque import, la couverture du jeu de données est remplacée en entier.
dataset = Dataset.objects.create(code="population", name="Population", source="Banque mondiale")
dataset.replace_coverage(
    [
        CoverageRecord(
            domain="population",
            subject_kind="territory",
            subject_key="FRA",
            granularity="country",
            valid_from=date(1980, 1, 1),
            valid_to=date(1981, 1, 1),
            stage="published",
        ),
    ]
)

world = resolve("population", "territory", date(1980, 6, 1), subject_keys=["FRA", "DEU"])
world["FRA"].can("open_profile")  # True
world["DEU"].status  # "unavailable"
```

`resolve` fait deux requêtes, quel que soit le nombre de sujets. Sans `subject_keys`, il renvoie tous les sujets connus ; ceux qui manquent sont indisponibles.

L'exemple dans [`example/`](example/) montre une carte où seule la France s'ouvre, en 1980 et en 2020, et les capteurs d'un bâtiment. Ses données sont fictives. Depuis le dépôt :

```sh
pip install -e ../django-temporal-core -e . --group dev
python manage.py migrate      # crée aussi le compte admin / admin, réservé au développement
python manage.py demo         # données d'exemple
python manage.py runserver    # http://localhost:8000
```

## Modèles

| Modèle | Rôle |
|---|---|
| `Dataset` | Un jeu de données, avec sa source et sa licence. `replace_coverage` remplace toute sa couverture |
| `CoverageRecord` | Ce jeu couvre ce sujet, dans ce domaine, sur cette période. Calculé, donc en lecture seule dans l'administration |
| `CoverageGap` | Une période attendue qu'aucun jeu n'a publiée. Calculé, donc en lecture seule dans l'administration |
| `SourceRule` | La place d'un jeu de données parmi les autres, pour un domaine et un sujet. Modifiable dans l'administration |
| `CoveragePolicy` | Ce qu'une donnée publiée permet dans un domaine. Modifiable dans l'administration, avec effet immédiat |

`subject_kind` et `subject_key` désignent un objet d'une autre application, comme `Subject` dans `django-indicators`. `valid_to` est le premier jour qui n'est plus couvert.

Une règle peut exiger une `granularity`. Par exemple, `open_profile` exige `country` et `navigate_children` exige `city`. Un pays documenté seulement par ses villes, avec un enregistrement `granularity="city"` au nom du pays, laisse alors descendre vers elles sans ouvrir de fiche nationale vide.

### Étapes et statuts

| Étape enregistrée (`stage`) | Statut affiché |
|---|---|
| aucune | `unavailable` |
| `announced` | `identified` : une source existe |
| `collecting`, `integrated`, `validated` | `collecting` : en préparation |
| `published`, mais `expires_at` est passé | `stale` : périmé |
| `published`, avec `is_complete=False` | `partial` : partiel |
| `published` | `available` : disponible |

Quand plusieurs enregistrements concernent un sujet, le statut est le meilleur, dans l'ordre du tableau. Les capacités s'additionnent. Une donnée partielle ou périmée n'ouvre rien, sauf si la règle a `accepts_partial` ou `accepts_stale`.

Le statut ne suffit pas pour décider d'ouvrir : un sujet `available` sans règle correspondante reste fermé. Utilisez `can()`, dans l'interface comme dans l'API.

### Quelle source croire d'abord

Pour un même type de donnée, chaque pays peut avoir sa source officielle, ou n'en avoir aucune. `SourceRule` le dit, et `SourceRanking` en déduit l'ordre et le rôle de chaque source :

```python
from django_data_coverage.models import SourceRule
from django_data_coverage.ranking import SourceRanking

population = {"domain": "population", "subject_kind": "territory"}
SourceRule.objects.create(dataset=insee, subject_key="FRA", authority="official", **population)
# Sans subject_key, la règle vaut pour tous les sujets.
SourceRule.objects.create(
    dataset=world_bank, authority="international", support="validation", **population
)

ranking = SourceRanking("population", "territory")  # une seule requête, pour tous les sujets
ranking.rank("FRA", ["world-bank", "insee"])  # insee : reference ; world-bank : validation
ranking.rank("DEU", ["world-bank"])[0].is_official  # False : référence faute de mieux
```

- Donnez à `rank` les jeux qui ont une donnée sur le sujet. Le premier est la référence (`reference`).
- Les autres complètent la référence (`enrichment`) ou servent à la vérifier (`validation`), selon `support`.
- L'ordre est `official`, `international`, `community`, puis les jeux sans règle. `position` permet d'y déroger : `-1` passe devant tout le monde.
- Une règle pour un sujet remplace la règle générale du même jeu de données.

Le classement ne supprime, ne mélange et ne cache aucune donnée.

### Ce qui manque encore

```python
from django_data_coverage.gaps import missing_periods

expected = [("FRA", date(1950, 1, 1), None), ("DEU", date(1950, 1, 1), None)]
for key, start, end in missing_periods("population", "territory", expected):
    ...  # aucun jeu de données n'a publié de données complètes sur cette période
```

L'application dit ce qui est attendu, et pour quand. Elle peut enregistrer le résultat dans `CoverageGap`, que l'administration affiche.

### Données réservées

`audience` nomme le public autorisé à savoir que la donnée existe ; vide, elle est publique. `resolve(..., audiences=["staff"])` ajoute les données de ce public. Par défaut, une donnée réservée donne le même résultat qu'une donnée absente. C'est à l'application de vérifier à quels publics appartient l'utilisateur.

### Audit

Tous les modèles ont l'`AuditMixin` de `django-boosted` : qui a créé ou modifié la ligne, et quand. Par défaut, seule la clé de l'utilisateur est enregistrée, pas son nom. Les réglages `DJANGO_BOOSTED_AUDIT_USER_*` restent utilisables et ne demandent jamais de nouvelle migration.

### Réagir à un changement

Le signal `django_data_coverage.coverage_replaced` est envoyé après la validation de la transaction, avec `dataset` et `using`, par exemple pour vider un cache. Il ne l'est ni quand une règle change, ni quand une donnée expire. Un cache doit donc aussi tenir compte des règles et d'`expires_at`.

Le schéma lu par d'autres langages est décrit dans le [contrat SQL](https://github.com/worldincontext/worldincontext/tree/main/contracts/data-coverage).

## Erreurs

| Erreur | Cause | Que faire |
|---|---|---|
| `ValidationError` dans `replace_coverage` | Étape inconnue ou champ obligatoire vide | Corriger l'enregistrement ; l'ancienne couverture est conservée |
| `IntegrityError` sur `…_period` | La période finit avant de commencer | Corriger les dates ; l'ancienne couverture est conservée |
| `Dataset.DoesNotExist` | Le jeu de données n'est pas enregistré | Appeler `save()` d'abord |
| `ProtectedError` | Suppression d'un jeu de données qui a encore une couverture | Appeler `replace_coverage([])` d'abord |
| `TypeError` sur `day` | Un `datetime` au lieu d'une `date` | Passer une `date` |

## Limites de cette version

- La couverture n'est pas historisée : c'est un résultat recalculé, qui décrit l'état présent. L'historique appartient aux données elles-mêmes.
- La bibliothèque ne calcule pas la couverture à partir d'autres bibliothèques. L'application appelle `replace_coverage` après ses imports.
- La seule mesure de qualité est `is_complete`. Il n'y a pas encore de note de qualité.
- Les dates sont exactes. Pour une période incertaine, choisissez les limites à couvrir.
- Une faute de frappe dans un domaine n'est pas détectée ; elle n'ouvre rien.
- `replace_coverage` réécrit toutes les lignes : `created_at` et `updated_at` y donnent la date du dernier calcul.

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
