# django-temporal-core

Des enregistrements Django qui répondent à deux questions distinctes :

- **Validité** : quand le fait s'applique-t-il dans le monde ?
- **Connaissance** : quand notre système l'a-t-il tenu pour vrai ?

Une correction n'efface jamais ce qui était connu avant, et une date connue à l'année près n'est jamais transformée en date exacte. La bibliothèque ne collecte pas de données et ne décide pas de ce qui est vrai.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. La bibliothèque n'utilise aucune fonction propre à une base de données : les tests passent sur SQLite, PostgreSQL et MySQL. Oracle n'a pas été testé. Le package n'est pas encore sur PyPI :

```sh
pip install "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui écrit
    "django_boosted.middleware.CurrentUserMiddleware",
]
```

[`django-boosted`](https://github.com/octolo/django-boosted) s'installe avec la bibliothèque. Il demande `django.contrib.admin`, même si vous n'ouvrez pas l'administration au public.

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

Lancez ensuite `makemigrations` et `migrate`.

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
| `NoCertainOverlap(fields, name)` | Règle : pas deux versions certainement valides le même jour pour les mêmes `fields` |
| `OnePerPeriod(fields, name)` | Règle : une seule version pour exactement la même période possible |
| `loading.VersionLoader` | Base d'un import : écrit les faits d'une source, remplace ceux qui changent et met de côté ceux qui sont inutilisables |
| `str(version.valid)` | Période lisible : `[1980, ..)` pour « depuis 1980 », `?` pour une borne inconnue |

Si un territoire disparaît « en 1990 » et qu'un autre lui succède « en 1990 », `as_of(date(1990, 6, 1))` renvoie les deux, marqués comme incertains.

Le schéma lu par d'autres langages est décrit dans le [contrat SQL](https://github.com/worldincontext/worldincontext/tree/main/contracts/temporal-core).

## Règles entre versions

`VersionedRecord` interdit déjà deux versions certaines et contradictoires d'un même `record_id`. Une application peut ajouter ses propres règles :

```python
class Meta(VersionedRecord.Meta):
    constraints = [
        *VersionedRecord.Meta.constraints,
        NoCertainOverlap(fields=["product"], name="%(app_label)s_%(class)s_one_price"),
    ]
```

### Ce que garantit la base, et ce que garantit la bibliothèque

| Garantie | Assurée par |
|---|---|
| Bornes cohérentes avec leur précision, période non vide, champs obligatoires | La base (`CHECK`, `NOT NULL`), même pour du SQL direct |
| Pas de versions en conflit | La bibliothèque : `save`, `bulk_create`, `correct`, `change` et les formulaires |
| Pas de modification ni de suppression de l'historique | La bibliothèque : `save`, `update`, `delete` et `bulk_create` refusent |

Ces règles tiennent aussi quand plusieurs processus écrivent en même temps. La première écriture d'une transaction verrouille le modèle, grâce à une ligne de la table `django_temporal_core_knowledgeclock`, jusqu'à la fin de la transaction. Deux conséquences :

- Une longue transaction d'import fait attendre les autres écritures du même modèle. Les lectures ne sont jamais bloquées.
- Il faut le niveau d'isolation `READ COMMITTED`, celui de Django par défaut.

`loaddata`, `QuerySet._raw_delete`, les suppressions en cascade et le SQL direct contournent la bibliothèque. Seul Django doit écrire dans ces tables.

## Qui a écrit quoi

`VersionedRecord` hérite de l'`AuditMixin` de django-boosted. Une version n'est écrite que deux fois, et ces champs décrivent ces deux moments :

| Champ | Sens |
|---|---|
| `created_by`, `created_at` | Qui a enregistré cette version, et quand |
| `updated_by`, `updated_at` | Dernière écriture : qui l'a remplacée ou retirée. Identique à la création tant que la version est courante |

- Le contenu d'une version reste immuable. Une nouvelle version a son propre auteur : ces champs ne sont pas copiés, et `correct()` ou `change()` les refusent en argument.
- `known_from` et `known_to` restent la référence pour les requêtes. `created_at` ne sert qu'au suivi.
- Sans utilisateur connu (script, import), l'auteur est nul, ou vaut `DJANGO_BOOSTED_AUDIT_USER_FALLBACK`.

**Données personnelles.** L'historique ne s'efface pas. Seule la clé primaire de l'utilisateur est donc enregistrée, sans nom ni adresse. `DJANGO_BOOSTED_AUDIT_USER_FORMAT_FIELDS` permet d'en stocker davantage : ce sera définitif, et une suppression de compte ne l'effacera pas.

Pour vos autres modèles, `django_temporal_core.audit.AuditedModel` donne les mêmes champs. Contrairement à `AuditMixin` utilisé directement, il produit des migrations qui ne dépendent pas des réglages du projet.

## Sources

`Source` décrit un jeu de données publié : code, nom, éditeur, adresse, licence et note. Une seule table sert à toutes les bibliothèques qui enregistrent ce que disent des sources. Référez-vous-y avec une clé étrangère :

```python
from django.db import models
from django_temporal_core.models import Source, VersionedRecord


class Price(VersionedRecord):
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="prices")
```

Dans l'administration, chaque source mène à ce qu'elle dit. Décocher « is published » demande aux lecteurs de tout masquer. Un `VersionLoader` trouve la sienne avec `source_id`.

## Lieux

`Place` situe un fait : un lieu est connu par son code dans un registre, avec un nom, une précision, un point et une surface, tous facultatifs. Dans `django_temporal_core.places` :

- `find_or_add` donne la clé des lieux que citent des faits, et crée sans point ceux qui manquent ;
- `PlaceLoader()` leur donne ensuite un nom et un point, à partir de `PlaceFact`. C'est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre.

## Administration

```python
from django.contrib import admin
from django_temporal_core.admin import StateFilter, VersionedAdmin


@admin.register(Price)
class PriceAdmin(VersionedAdmin):
    list_display = ["product", "amount", "period", "state"]
    list_filter = [StateFilter, "product"]
```

`VersionedAdmin` ajoute à chaque version les boutons **Versions** (tout l'historique du fait), **Correct**, **Record a change** et **Retract**. Ils appellent `correct()`, `change()` et `retract()` : aucune version n'est modifiée.

- Corriger ou changer demande les permissions Django « add » et « change » du modèle. Retirer demande « change ».
- `revisions = ["correct", "retract"]` retire un bouton qui n'a pas de sens pour un modèle.
- `AuditedAdmin` affiche les champs d'audit d'un modèle sans versions. `related_list_link(libellé, "app.modele", "champ")` ajoute un bouton vers les lignes liées.
- `ReferenceAdmin` empêche en plus de modifier les champs de `identity` (`["code"]` par défaut) une fois la ligne créée.

## Erreurs

| Erreur | Cause | Que faire |
|---|---|---|
| `ImmutableHistoryError` | Modification ou suppression directe d'une version | Utiliser `correct`, `change` ou `retract` |
| `StaleVersionError` | La version a déjà été remplacée | Recharger la version courante |
| `ConflictingVersionError` | Une règle entre versions n'est pas respectée. C'est aussi une `IntegrityError` | Corriger la version existante |
| `IntegrityError` | Les bornes sont incohérentes | Construire la période avec `TemporalRange` |
| `temporal_core.E001` | `Meta` n'hérite pas de `VersionedRecord.Meta` | Ajouter l'héritage |

## Limites de cette version

- La validité est au jour près, de l'an 1 à l'an 9999, en calendrier grégorien proleptique. La date et le calendrier d'origine ne sont pas conservés après conversion.
- `known_at` porte sur ce que **ce système** avait enregistré. `published_on` est conservé, mais il n'existe pas encore de requête « ce qui était publié à telle date ».
- L'instant de connaissance est celui de la première écriture du modèle dans la transaction. Il augmente toujours, même si les horloges des serveurs diffèrent. Une transaction longue peut donc rendre visible, après coup, une version datée d'avant sa validation.
- L'historique est protégé par la bibliothèque, pas par la base. Utilisez `on_delete=PROTECT` pour éviter les suppressions en cascade.
- SQLite signale à chaque commande qu'il ne stocke pas les commentaires de colonnes (`fields.W163`). Vous pouvez ajouter ce code à `SILENCED_SYSTEM_CHECKS`.
- Les relations plusieurs-à-plusieurs ne sont pas copiées vers les nouvelles versions, et l'héritage multi-tables n'est pas pris en charge.
- Dans l'administration, une période se saisit avec six champs : deux dates et une précision pour chaque borne. Les libellés sont en anglais.
- `bulk_create` garde le `known_from` d'une sauvegarde, mais réécrit `created_at`, `updated_at` et, si un utilisateur est connu, `updated_by`.
- Il n'y a pas de modèle d'événement ponctuel ; `PartialDate` pourra servir à en construire un.

## Compatibilité et migrations

Tant que le package est en version 0.x, l'API Python peut changer entre deux versions mineures ; le journal le signale. Le contrat SQL est versionné à part (`SCHEMA_CONTRACT_VERSION`). Les tables appartiennent aux applications qui utilisent la bibliothèque : après une mise à jour, lancez `makemigrations` et relisez la migration produite.

## Contribuer

```sh
pip install -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests utilisent SQLite par défaut ; `DATABASE=postgres` ou `DATABASE=mysql` choisit [une autre base](../dev/README.md). Ils doivent être lancés depuis le dépôt complet, car ils utilisent `python/dev` et les fixtures partagées de `contracts/`.

## Licence

Apache 2.0.
