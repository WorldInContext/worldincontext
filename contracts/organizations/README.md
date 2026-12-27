# Contrat SQL de `organizations`

Ce contrat décrit les tables de `django-organizations` que Rust lit directement dans la base. Tout changement de sens ou de nom change la version (`SCHEMA_CONTRACT_VERSION`). Les requêtes qui les lisent sont celles du produit : [`companies_map.sql`](../worldincontext/v1/companies_map.sql) et [`company_facts.sql`](../worldincontext/v1/company_facts.sql).

## Tables (version 1)

Toutes portent le préfixe `organizations_`.

| Table | Colonnes utiles |
|---|---|
| `organization` | `id` (UUID), `same_as_id` (la même organisation, enregistrée avant qu'on le sache). `label` est réservé à l'administration |
| `code` | `scheme_id`, `code` |
| `lifespan` | Sa validité va de la création à la fermeture |
| `statement` | `property_id`, `value`, `label` (sens d'un code), `number` (pour trier) |
| `site` | `kind_id`, `country` (ISO 3166-1 alpha-2), `place`, `place_code`, `latitude`, `longitude`, `is_approximate` |
| `codescheme`, `property`, `sitekind` | `key`, `name` |
| `wantedorganization` | Demandes d'import : hors contrat, ne pas publier |

Les quatre tables de faits ont aussi `organization_id`, `origin`, `source` et les colonnes du [contrat temporel](../temporal-core/README.md) version 1.

## Règles

- **Désigner une organisation** hors de ces tables : le couple (`codescheme.key`, `code.code`), sans espaces ni ponctuation. Exemple : `siren` et `552032534`. Jamais le nom.
- **Lire ensemble** les faits d'une organisation et de celles dont `same_as_id` la désigne : `coalesce(same_as_id, id)` donne l'identité à montrer.
- `origin` dit quelle source parle. Des sources différentes peuvent se contredire le même jour ; une même source, jamais avec certitude. Le lecteur choisit laquelle croire et doit la nommer.
- Une organisation sans `lifespan` n'a pas de dates connues. Ne la montrez pas comme existante.
- `is_approximate` : la position est celle de la ville, ou a été arrondie. Ne dites pas que c'est l'adresse.
- `number` est la borne basse quand `value` est une tranche, comme « 250 à 499 » : montrez `value`.

Les colonnes d'audit (`created_by`, `created_at`, `updated_by`, `updated_at`) ne font pas partie du contrat.
