# Contrat SQL de `data-coverage`

Ce contrat décrit les tables de `django-data-coverage` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`.

- [`v1/status.sql`](v1/status.sql) : le statut de chaque sujet.
- [`v1/capabilities.sql`](v1/capabilities.sql) : ce qu'on peut ouvrir. Une action sans ligne doit être refusée, même si le client la demande.
- [`v1/source_rules.sql`](v1/source_rules.sql) : l'ordre de confiance des sources pour un sujet. Les cas communs sont dans [`v1/ranking.json`](v1/ranking.json).
- [`v1/fixtures.json`](v1/fixtures.json) : des cas synthétiques que chaque implémentation doit satisfaire. Les tests Python vérifient que le SQL et `resolve()` donnent le même résultat.

`status.sql` et `capabilities.sql` prennent les mêmes paramètres et n'utilisent aucune fonction propre à une base. Lancez-les dans la même transaction en lecture répétable, sinon la couverture peut changer entre les deux.

## Tables (version 1)

| Table | Colonnes utiles |
|---|---|
| `django_data_coverage_coveragerecord` | `dataset_id`, `domain`, `subject_kind`, `subject_key`, `granularity`, `valid_from`, `valid_to`, `stage`, `is_complete`, `expires_at`, `audience` |
| `django_data_coverage_coveragepolicy` | `domain`, `capability`, `granularity`, `accepts_partial`, `accepts_stale` |
| `django_data_coverage_dataset` | `code`, `name`, `source`, `url`, `license`, `computed_at` |
| `django_data_coverage_sourcerule` | `dataset_id`, `domain`, `subject_kind`, `subject_key`, `authority`, `position`, `support` |

Les colonnes `created_by`, `updated_by`, `created_at` et `updated_at` sont réservées au back-office et ne font pas partie du contrat.

## Règles

- La période est semi-ouverte : `[valid_from, valid_to)`. Une date nulle signifie qu'il n'y a pas de limite de ce côté.
- `stage` vaut `announced`, `collecting`, `integrated`, `validated` ou `published`. Seul `published` peut ouvrir quelque chose.
- Une donnée est périmée dès que `expires_at` est atteint. Une valeur nulle signifie qu'elle ne périme pas.
- `audience` vide signifie public. Les requêtes de référence ne lisent que le public. Pour un utilisateur connecté, remplacez `record.audience = ''` par une liste qui contient `''` et ses publics, dans les deux requêtes. Ne signalez jamais à un client qu'une donnée réservée existe.
- Plusieurs lignes peuvent concerner le même sujet et le même jour. Le statut est le meilleur d'entre elles et les capacités s'additionnent.
- Un sujet sans ligne est `unavailable`.
- La première source de `source_rules.sql` **qui a une donnée à montrer** est la référence, même si `authority` n'est pas `official`. Les autres ont le rôle `support`. Un jeu de données sans règle vient en dernier, avec le rôle `enrichment` ; à égalité, l'ordre est celui du code, octet par octet. Le classement ne rend visible aucune donnée : filtrez d'abord ce qui est public.
- La couverture d'un jeu de données est remplacée en entier dans une transaction. Les `id` des lignes ne sont donc pas stables.
