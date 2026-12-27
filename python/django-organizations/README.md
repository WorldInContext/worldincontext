# django-organizations

Des organisations de tous pays (sociétés, associations, organismes publics) dont les codes, les noms, les activités et les adresses changent avec le temps, et viennent de plusieurs sources. Fonctionne avec toutes les bases de Django.

Une organisation n'est qu'une identité stable. Tout le reste est un fait daté et sourcé, construit sur [`django-temporal-core`](../django-temporal-core/). Chaque fait dit aussi quelle source parle (`origin`) : les sources ne s'écrasent jamais, et c'est le lecteur qui choisit laquelle croire.

La bibliothèque ne connaît aucun pays ni aucun registre. **Ajouter un pays, c'est ajouter des entrées de vocabulaire et un import, jamais une migration.**

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI :

```sh
pip install \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
  "django-organizations @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-organizations"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    "django.contrib.admin",
    # ...
    "django_temporal_core",
    "django_organizations",
]
```

Pour essayer l'exemple depuis le dépôt : `pip install -e ../django-temporal-core -e . --group dev`, puis `python manage.py migrate`, `demo` et `runserver`.

## Modèles

| Modèle | Rôle |
|---|---|
| `Organization` | Identité stable (UUID). `label` est un repère pour l'administration, jamais un nom à afficher |
| `Code` | Identifiant dans un `CodeScheme` : SIREN, LEI, CIK… |
| `Lifespan` | De la création à la fermeture |
| `Statement` | Valeur d'une `Property` : nom, activité, forme juridique, effectif… `number` permet de trier |
| `Site` | Siège ou autre lieu (`SiteKind`), en degrés WGS 84 |
| `WantedOrganization` | Organisation à aller chercher au prochain import, quand un registre est trop grand pour être copié |
| `CodeScheme`, `Property`, `SiteKind` | Vocabulaires fournis par votre projet |

Les faits héritent de `VersionedRecord` : `correct`, `change`, `retract`, `objects.as_of`, `objects.with_certainty`.

## Désigner une organisation depuis une autre application

Enregistrez le couple **(schéma, code)**, par exemple `("siren", "552032534")`, sans espaces ni ponctuation. Il existe avant que l'organisation soit importée, il a le même sens dans toutes les bases, et `Code` le relie à l'organisation. N'utilisez jamais le nom.

## Importer d'une source

`OrganizationLoader` (`django_organizations.loading`) enregistre des faits (`OrganizationFact`, `CodeFact`, `LifespanFact`, `StatementFact`, `SiteFact`) et les révise quand la source change. C'est une destination pour [`django-data-bridge`](../django-data-bridge/), sans en dépendre.

- **Croisement :** une organisation qui a le même code dans une autre source est la même. Donnez les codes du plus fiable au moins fiable : le premier connu décide. Si plusieurs organisations conviennent, rien n'est fusionné.
- **Lien après coup :** si une source montre que deux organisations déjà enregistrées sont la même, `same_as` de la seconde désigne la première. Rien n'est supprimé : videz `same_as` dans l'administration pour défaire le lien. Lisez leurs faits ensemble.
- Deux entrées d'une même source ne sont jamais fusionnées, même avec le même code.
- Un fait corrigé à la main n'est jamais écrasé.

## Limites de cette version

- Pas de liens entre organisations (filiales, successions) ni de personnes.
- Une fusion faite à tort, ou manquée, ne se corrige pas encore dans l'administration.
- Les coordonnées sont des nombres : pour les croiser avec des contours, utilisez PostGIS dans votre projet.

Le schéma lu par Rust est décrit dans le [contrat SQL](../../contracts/organizations/).

## Contribuer

```sh
ruff check . && ruff format --check .
pytest                    # SQLite ; DATABASE=postgres ou mysql pour les autres
```

## Licence

Apache 2.0.
