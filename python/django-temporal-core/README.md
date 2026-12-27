# django-temporal-core

Des enregistrements Django qui répondent à deux questions distinctes :

- **Validité** : quand le fait s'applique-t-il dans le monde ?
- **Connaissance** : quand notre système l'a-t-il tenu pour vrai ?

Une correction n'efface jamais ce qui était connu avant, et une date connue à l'année près n'est jamais transformée en date exacte. La bibliothèque ne collecte pas de données et ne décide pas de ce qui est vrai.

## Installation

Il faut Python 3.12, Django 6.0 ou 6.1, et PostgreSQL avec l'extension `btree_gist`. Le package n'est pas encore sur PyPI :

```sh
pip install "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core"
```

```python
INSTALLED_APPS = [
    # ...
    "django.contrib.postgres",
    "django_temporal_core",
]
```

## Démarrage

```python
from django.db import models
from django_temporal_core.models import VersionedRecord


class Price(VersionedRecord):
    product = models.ForeignKey("Product", on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta(VersionedRecord.Meta):  # cet héritage est obligatoire si vous déclarez Meta
        pass
```

Après `makemigrations`, ajoutez `BtreeGistExtension()` (de `django.contrib.postgres.operations`) au début des opérations de votre première migration.

```python
from datetime import date
from django_temporal_core import PartialDate, TemporalRange

price = Price.objects.create(
    product=notebook,
    amount=2,
    valid=TemporalRange(PartialDate.year(2020), PartialDate.open()),
)

# Le prix a changé dans le monde.
new_price = price.change(on=date(2024, 3, 1), amount="2.50")

# Nous nous étions trompés.
new_price = new_price.correct(amount="2.40")

Price.objects.as_of(date(2024, 4, 1))  # meilleures connaissances actuelles
Price.objects.as_of(date(2024, 4, 1), known_at=t)  # ce que le système savait à l'instant t
```

L'exemple complet est dans [`example/`](example/), avec son administration Django. Depuis le dépôt :

```sh
(cd .. && docker compose up -d --wait)  # PostgreSQL
pip install -e . --group dev
python manage.py migrate                # crée aussi le compte admin / admin, réservé au développement
python manage.py demo                   # données d'exemple
python manage.py runserver              # http://localhost:8000
```

Les détails sont dans [`python/dev`](https://github.com/worldincontext/worldincontext/tree/main/python/dev).

## API publique

| Élément | Rôle |
|---|---|
| `PartialDate` | Date avec sa précision : `day`, `month`, `year`, `decade`, `century`, `between`, `open`, `unknown` |
| `TemporalRange(start, end)` | Intervalle `[start, end)`. `TemporalRange.whole_year(2020)` désigne exactement l'année 2020, sans incertitude |
| `VersionedRecord` | Modèle abstrait. Une ligne est une version ; `record_id` relie les versions d'un même fait |
| `version.correct(valid=…, **champs)` | Remplace une version erronée ou incomplète |
| `version.change(on=…, **champs)` | Enregistre un changement survenu dans le monde |
| `version.retract()` | Retire une version sans la remplacer |
| `objects.as_of(valid_at, known_at=None)` | Versions peut-être valides ce jour-là, selon les connaissances choisies |
| `objects.current()` | Versions courantes |
| `objects.with_certainty(valid_at)` | Ajoute `certainly_valid`, faux si la validité ce jour-là est seulement possible |
| `julian_to_gregorian(année, mois, jour)` | Convertit une date du calendrier julien |

Si un territoire disparaît « en 1990 » et qu'un autre lui succède « en 1990 », `as_of(date(1990, 6, 1))` renvoie les deux, marqués comme incertains.

Le schéma lu par d'autres langages est décrit dans le [contrat SQL](https://github.com/worldincontext/worldincontext/tree/main/contracts/temporal-core).

## Erreurs

| Erreur | Cause | Que faire |
|---|---|---|
| `ImmutableHistoryError` | Modification ou suppression directe d'une version | Utiliser `correct`, `change` ou `retract` |
| `StaleVersionError` | La version a déjà été remplacée | Recharger la version courante |
| `ConcurrentRevisionError` | La version a été enregistrée après le début de la transaction | Recommencer dans une nouvelle transaction |
| `IntegrityError` | Deux versions du même fait sont certainement valides le même jour, ou les bornes sont incohérentes | Corriger la version existante |
| `temporal_core.E001` | `Meta` n'hérite pas de `VersionedRecord.Meta` | Ajouter l'héritage |
| `data type uuid has no default operator class` | Extension absente | Ajouter `BtreeGistExtension()` à la migration |

## Limites de cette version

- La validité est au jour près, de l'an 1 à l'an 9999, en calendrier grégorien proleptique. La date et le calendrier d'origine ne sont pas conservés après conversion.
- `known_at` porte sur ce que **ce système** avait enregistré. `published_on` est conservé, mais il n'existe pas encore de requête « ce qui était publié à telle date ».
- L'instant de connaissance est le début de la transaction. Une transaction longue peut donc rendre visible, après coup, une version datée d'avant sa validation.
- L'immuabilité est assurée par Django, pas par PostgreSQL : du SQL direct ou une suppression en cascade peut effacer l'historique. Utilisez `on_delete=PROTECT`.
- Les relations plusieurs-à-plusieurs ne sont pas copiées vers les nouvelles versions, et l'héritage multi-tables n'est pas pris en charge.
- Il n'y a pas encore de vues d'administration : le `ModelAdmin` standard peut créer une version, mais pas la modifier.
- Il n'y a pas de modèle d'événement ponctuel ; `PartialDate` pourra servir à en construire un.

## Compatibilité et migrations

Tant que le package est en version 0.x, l'API Python peut changer entre deux versions mineures ; le journal le signale. Le contrat SQL est versionné à part (`SCHEMA_CONTRACT_VERSION`). Les tables appartiennent aux applications qui utilisent la bibliothèque : après une mise à jour, lancez `makemigrations` et relisez la migration produite.

## Contribuer

```sh
pip install -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests demandent un PostgreSQL accessible et doivent être lancés depuis le dépôt complet, car ils utilisent `python/dev` et les fixtures partagées de `contracts/`.

## Licence

Apache 2.0.
