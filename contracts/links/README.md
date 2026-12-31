# Contrat SQL de `links`

Ce contrat décrit les tables de `django-links` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. Les tests Python exécutent la requête de `v1` sur PostgreSQL.

[`links.sql`](v1/links.sql) donne les liens d'une partie un jour donné, dans les deux sens.

## Tables (version 1)

Toutes portent le préfixe `django_links_`.

| Table | Colonnes utiles |
|---|---|
| `link` | `source_id`, `kind_id`, `origin_id`, `destination_id`, `code`, `title`, `value`, `evidence`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |
| `party` | `kind`, `key`, `label` |
| `kind` | `code`, `name`, `reverse_name`, `description`, `theme`, `unit`, `keeps_each_last`, `position` |

## Règles

- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- Un lien va de l'origine vers la destination. `name` se lit depuis l'origine (« Exporte vers »), `reverse_name` depuis la destination (« Importe de »).
- `value` est un entier dans l'unité du type, et peut être négatif. Il est nul exactement quand le type n'a pas d'unité.
- **Un lien sans valeur** est vrai pendant toute sa période de validité. Une borne inconnue le rend possible, pas certain.
- **Un lien avec une valeur** décrit une période passée ou un jour précis. La requête donne la dernière période connue à la date demandée, si elle a commencé moins de cinq ans avant : montrez toujours cette période.
- **Quand le type a `keeps_each_last`**, comme la fortune d'une personne, chaque partie garde sa propre dernière période, toujours dans les cinq ans. Montrez-la sur chaque ligne, et n'additionnez rien.
- Deux sources ou deux types ne s'additionnent pas. L'export déclaré par un pays et l'import déclaré par l'autre décrivent la même chose.
- L'absence de ligne signifie que ce système n'a rien enregistré, pas qu'il n'y a pas de lien, ni que la valeur est zéro.
- `kind` et `key` relient une partie à un objet d'une autre application. Ce package ne le résout pas. `label` sert si elle n'a pas de meilleur nom.

## Colonnes d'audit

`created_by`, `created_at`, `updated_by` et `updated_at` servent au suivi interne et ne font pas partie du contrat. Un lecteur ne doit ni les utiliser ni les publier.
