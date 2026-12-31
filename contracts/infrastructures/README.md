# Contrat SQL de `infrastructures`

Ce contrat décrit les tables de `django-infrastructures` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée une nouvelle version. Les requêtes du produit sont [`infrastructures.sql`](../worldincontext/v1/infrastructures.sql) et [`infrastructure_lines.sql`](../worldincontext/v1/infrastructure_lines.sql) ; les tests de l'API les exécutent.

## Tables (version 1)

Toutes portent le préfixe `django_infrastructures_`.

| Table | Colonnes utiles |
|---|---|
| `infrastructure` | `source_id`, `category_id`, `code`, `name`, `place`, `owner`, `size`, `rank`, `shape`, `seen_on`, `evidence`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |
| `category` | `kind_id`, `code`, `name`, `position` |
| `kind` | `code`, `name`, `description`, `is_line`, `unit`, `position` |

## Règles

- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- `valid` va de l'ouverture à la fermeture. **Quand le début est inconnu, ne rien montrer avant `seen_on`**, un jour où la source dit que l'infrastructure existe.
- **Quand la fin est inconnue**, la source ne suit plus l'infrastructure. Elle est certaine jusqu'à `published_on`, et seulement possible ensuite.
- `size` est dans l'unité du type, par exemple des mégawatts. **Il est nul quand il n'est pas connu** : ne jamais afficher zéro à sa place.
- `rank` vaut 1 pour les plus importantes. Il ne compare que les infrastructures d'un même type.
- `shape` est un point, ou un tracé quand `is_line` est vrai, en WGS 84. Un tracé peut être simplifié par sa source : il ne sert pas à se diriger.
- L'absence de ligne signifie que ce système n'a rien enregistré, pas qu'il n'y avait rien.

## Colonnes d'audit

`created_by`, `created_at`, `updated_by` et `updated_at` servent au suivi interne et ne font pas partie du contrat. Un lecteur ne doit ni les utiliser ni les publier.
