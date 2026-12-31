# Contrat SQL de `heritage`

Ce contrat décrit les tables de `django-heritage` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. Les tests Python exécutent les requêtes de `v1` sur PostgreSQL.

| Fichier | Rôle |
|---|---|
| [`kinds.sql`](v1/kinds.sql) | Les listes qui ont des sites : patrimoine mondial, monuments |
| [`sites.sql`](v1/sites.sql) | Les sites d'une liste un jour donné |
| [`site.sql`](v1/site.sql) | La fiche d'un site |
| [`sources.sql`](v1/sources.sql) | Les sources à citer |

## Règles

- Les tables portent le préfixe `django_heritage_`. `site` suit le [contrat temporel](../temporal-core/README.md) version 1.
- `starts_when` dit ce qu'est le début de la période : `built`, sa construction, ou `listed`, sa protection. Avec `listed`, le site existait déjà avant : ne jamais écrire qu'il a été construit ce jour-là.
- `built` et `since` sont des mots à montrer, pas des dates à calculer. Vide veut dire inconnu.
- Un site sans point est connu mais ne se dessine pas. Le point d'un site étendu, comme un parc, n'est qu'un repère.
- `renown` ne sert qu'à trier. Il ne dit rien de la valeur d'un site.
- La table des sources est commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer les sites d'une source dont `is_published` est faux.
- `created_by`, `created_at`, `updated_by` et `updated_at` ne font pas partie du contrat.
