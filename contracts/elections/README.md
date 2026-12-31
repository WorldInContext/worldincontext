# Contrat SQL de `elections`

Ce contrat décrit les tables de `django-elections` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. Les tests Python exécutent les requêtes de `v1` sur PostgreSQL.

## Requêtes (version 1)

| Fichier | Rôle |
|---|---|
| [`elections.sql`](v1/elections.sql) | Les scrutins connus, et qui est arrivé en tête dans l'ensemble |
| [`results.sql`](v1/results.sql) | Qui est arrivé en tête dans chaque lieu, pour un scrutin ou pour un lieu |
| [`result.sql`](v1/result.sql) | Le résultat complet d'un scrutin dans un lieu |
| [`sources.sql`](v1/sources.sql) | Les sources à citer |

## Tables

Toutes portent le préfixe `django_elections_`.

| Table | Colonnes utiles |
|---|---|
| `election` | `code`, `source_id`, `kind`, `name`, `round`, `question`, `held_on`, `place_kind`, `place_key`, `note` |
| `choice` | `election_id`, `code`, `name`, `affiliation_id` |
| `affiliation` | `scheme`, `code`, `name`, `color` |
| `result` | `election_id`, `place_kind`, `place_key`, `label`, `registered`, `voters`, `blank`, `spoiled`, `expressed`, `votes`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |

## Règles

- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- Un tour est un scrutin : les deux tours d'une élection sont deux lignes, de même `name`, avec un `round` différent.
- `votes` est une liste de `{"choice", "votes"}`, le choix le plus voté d'abord. `choice` est le `code` d'un choix du même scrutin.
- **Un nombre nul n'a pas été donné par la source.** Un client ne doit jamais afficher zéro à sa place. Un choix absent d'un lieu n'y était pas proposé, ou n'a pas été donné.
- `expressed` est le nombre de suffrages exprimés selon la source. Il peut différer un peu de la somme des votes : la source n'est pas corrigée. Les parts se calculent sur `expressed`.
- `blank` et `spoiled` sont nuls quand la source compte ensemble les bulletins blancs et nuls : leur total est alors `voters - expressed`.
- `expressed` dépasse `voters` là où chaque électeur a plusieurs voix. Ce n'est alors pas une part des votants, et le nombre de blancs et nuls est inconnu.
- Arriver en tête dans un lieu ne veut pas dire être élu.
- `affiliation` est un parti ou une étiquette donnée par une administration, que le candidat peut contester. Le dire au lecteur.
- `place_kind` et `place_key` relient un résultat à un lieu d'une autre application. Ce package ne les résout pas. `label` n'est qu'une aide à l'affichage.

## Colonnes d'audit

`created_by`, `created_at`, `updated_by` et `updated_at` servent au suivi interne et ne font pas partie du contrat. Un lecteur ne doit ni les utiliser ni les publier.
