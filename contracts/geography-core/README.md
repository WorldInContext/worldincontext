# Contrat SQL de `geography-core`

Ce contrat décrit les tables que Django écrit et que Rust lit directement dans PostgreSQL. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`.

- [`v1/map.sql`](v1/map.sql) : la requête de référence, qui donne les contours et les noms à une date, selon une perspective.
- [`v1/fixtures.json`](v1/fixtures.json) : des cas synthétiques que chaque implémentation doit satisfaire. Les tests Python les vérifient déjà.

## Tables (version 1)

| Table | Colonnes propres |
|---|---|
| `geography_territory` | `id` (`uuid`, identité stable), `label` (réservé à l'administration, à ne pas exposer) |
| `geography_territoryname` | `territory_id`, `language` (BCP 47), `name` |
| `geography_territorycode` | `territory_id`, `scheme_id`, `code` |
| `geography_typeassignment` | `territory_id`, `type_id`, `perspective_id` |
| `geography_geometryversion` | `territory_id`, `perspective_id`, `geometry` (`geometry(Geometry, 4326)`, longitude puis latitude) |
| `geography_territoryemblem` | `territory_id`, `kind` (`flag` ou `coat-of-arms`), `image` (clé d'une image, qui peut manquer), `is_unofficial` |
| `geography_emblemimage` | `key`, `content` (`bytea`), `media_type`, `author`, `license`, `license_url`, `page_url`, `restrictions` ; `checksum` pour l'import |
| `geography_territoryrelation` | `subject_id`, `type_id`, `object_id`, `perspective_id` |
| `geography_perspective`, `geography_codescheme`, `geography_territorytype`, `geography_relationtype` | `id`, `key` (clé stable), `name`, `description` ; `by_parent` pour les perspectives |

Les six tables de faits (noms, codes, types, contours, emblèmes, relations) ont aussi une colonne `source` et toutes les colonnes du [contrat temporel](../temporal-core/README.md), dont elles suivent les règles.

## Règles

- Utilisez `key` pour désigner une perspective, un type ou un système de codes. Les `id` numériques changent d'une base à l'autre.
- La perspective est toujours un choix explicite de l'appelant, et doit être indiquée à l'utilisateur.
- Un territoire peut apparaître plusieurs fois dans `map.sql` si ses contours sont incertains ce jour-là (`certainly_valid` faux). `names` peut de même contenir plusieurs noms, les certains d'abord, ou être vide.
- Les géométries sont valides, non vides et en deux dimensions. Ce ne sont pas toujours des polygones : un territoire peut être un point.
- Le cinquième paramètre de `map.sql` ne garde que les territoires reliés à un autre par une relation dont le type a la clé `part-of`, dans la même perspective et ce jour-là. Une perspective dont `by_parent` est vrai a trop de contours : ne la demandez jamais en entier.
- Un emblème sans image ne se montre pas. Montrez toujours l'auteur et la licence de l'image. `is_unofficial` faux ne prouve pas que l'emblème est officiel.
- Une relation se lit `subject` `type` `object`, par exemple « Allemagne `successor-of` Allemagne de l'Est ».

## Colonnes d'audit

Les tables ont aussi `created_by`, `created_at`, `updated_by` et `updated_at`. Elles servent au suivi interne et ne font pas partie du contrat : `created_by` et `updated_by` désignent des utilisateurs. Un lecteur ne doit ni les utiliser ni les publier.
