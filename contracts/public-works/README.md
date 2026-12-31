# Contrat SQL de `public-works`

Ce contrat décrit les tables de `django-public-works` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. Les tests Python exécutent les requêtes de `v1` sur PostgreSQL.

## Requêtes (version 1)

| Fichier | Rôle |
|---|---|
| [`places.sql`](v1/places.sql) | Les lieux qui ont des travaux un jour donné, et leur nombre |
| [`works.sql`](v1/works.sql) | Les travaux d'un lieu, les 1 000 plus chers au plus |
| [`sources.sql`](v1/sources.sql) | Les sources à citer et la période qu'elles couvrent |
| [`amount_kinds.sql`](v1/amount_kinds.sql) | Le sens de chaque montant |
| [`searchable.json`](v1/searchable.json) | Les cas communs de la recherche dans les titres : Python et Rust doivent donner le même résultat |

## Tables

Toutes portent le préfixe `django_public_works_`.

| Table | Colonnes utiles |
|---|---|
| `work` | `source_id`, `nature`, `reference`, `title`, `title_search`, `place_id`, `owner_name`, `owner_scheme`, `owner_code`, `program`, `category_scheme`, `category_code`, `amounts`, `contractors`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |
| `amountkind` | `code`, `name`, `description`, `is_cost`, `position` |

## Règles

- La table des lieux est commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#lieux). `place_id` y renvoie.
- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- `nature` dit ce qu'est une ligne : `works` pour des travaux, `purchases` pour les autres achats publics, `grants` pour des subventions. Ne pas les mélanger : une subvention peut payer un marché.
- `amounts` est une liste de `{"kind", "value", "currency", "with_tax"}`, avec au plus un montant par `kind`. `value` est un décimal exact, dans une chaîne. `with_tax` est nul si la source ne dit pas si les taxes sont comprises.
- `contractors` est la liste des entreprises retenues, `{"name", "scheme", "code"}`. `scheme` et `code` les relient à une organisation, et sont vides si leur code n'est pas connu. Une liste vide veut dire que la source n'en donne pas.
- **Un montant absent n'a pas été donné par la source.** Un client ne doit jamais afficher zéro à sa place, ni le calculer.
- Un coût prévu, un marché signé et un coût final sont trois `kind` différents : ne pas les comparer ni les additionner. Deux lignes peuvent aussi décrire les mêmes travaux, par exemple deux tranches ou deux aides : ne pas additionner les lignes.
- Le point d'un lieu sert à placer un repère. `level` dit à quelle précision : un point de niveau `municipality` n'est pas l'emplacement des travaux. Sans point, le lieu est connu mais ne se dessine pas. `citation` est à montrer avec les repères : des licences l'exigent.
- `scheme` et `code` relient un lieu à un territoire d'une autre application, et `owner_scheme` et `owner_code` un maître d'ouvrage à une organisation. Ce package ne résout ni l'un ni l'autre.

## Colonnes d'audit

`created_by`, `created_at`, `updated_by` et `updated_at` servent au suivi interne et ne font pas partie du contrat. Un lecteur ne doit ni les utiliser ni les publier.
