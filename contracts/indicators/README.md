# Contrat SQL de `indicators`

Ce contrat décrit les tables de `django-indicators` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. La requête de référence est [`v1/observations.sql`](v1/observations.sql) ; les tests Python l'exécutent.

## Tables (version 1)

Toutes portent le préfixe `django_indicators_`.

| Table | Colonnes utiles |
|---|---|
| `observation` | `series_id`, `value`, `value_decimals`, `status`, `method_id`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |
| `series` | `indicator_id`, `subject_id`, `source_id`, `unit_id`, `population`, `dimensions`, `dimensions_key` (usage interne) |
| `indicatordefinition` | `code`, `name`, `definition` |
| `subject` | `kind`, `key`, `label` |
| `unit` | `code`, `name`, `symbol` |
| `methodversion` | `code`, `version`, `description`, `url` |
| `dimension`, `dimensionvalue` | `code`, `name`, et `dimension_id` pour les valeurs |
| `indicatordefinition_dimensions` | Dimensions permises pour un indicateur |
| `seriescomparison` | Suivi interne des écarts entre deux séries : hors contrat, ne pas publier |

## Règles

- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- `value` est un décimal exact, avec 26 chiffres avant la virgule et 12 après. Le lire dans un flottant peut l'altérer. `value_decimals` donne le nombre de décimales publiées : `0.100000000000` avec `value_decimals` à 2 s'affiche `0.10`.
- `value` est nulle exactement quand `status` vaut `missing`, `not_applicable`, `not_collected` ou `suppressed`. Elle est présente, éventuellement à zéro, pour `reported`, `provisional`, `estimated` et `forecast`. La base le garantit. Un client ne doit jamais afficher zéro à la place d'une valeur nulle.
- L'absence de ligne signifie que ce système n'a rien enregistré. Ce n'est pas `not_collected`.
- `dimensions` associe un code de dimension à un code de valeur, par exemple `{"sex": "F"}`. `{}` désigne le total.
- Une série n'est jamais modifiée. Deux séries ne doivent pas être additionnées ni comparées sans vérifier unité, population et méthode.
- Pour une série et une période données, il y a au plus un chiffre tenu pour vrai à un instant donné. `django-indicators` le vérifie à l'écriture. Une même série peut avoir des périodes qui se chevauchent : le lecteur doit accepter plusieurs lignes.
- `subject.key` est l'identifiant stable de l'objet dans l'application qui le possède. `label` n'est qu'une aide à l'affichage.

## Colonnes d'audit

Les tables ont aussi `created_by`, `created_at`, `updated_by` et `updated_at`. Elles servent au suivi interne et ne font pas partie du contrat : `created_by` et `updated_by` désignent des utilisateurs. Un lecteur ne doit ni les utiliser ni les publier.
