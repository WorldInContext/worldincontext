# Contrat SQL des organisations

Les sociétés et les institutions sont enregistrées par la bibliothèque [`django-organizationatlas`](https://github.com/octolo/python-organizationatlas). Rust lit ses tables directement, avec les requêtes du produit : [`companies_map.sql`](../worldincontext/v1/companies_map.sql) et [`company_facts.sql`](../worldincontext/v1/company_facts.sql). Les colonnes lues sont déclarées dans [`catalog.toml`](../worldincontext/v1/catalog.toml) : relancez les tests avant de changer de version de la bibliothèque.

## Tables

Toutes portent le préfixe `django_organizationatlas_`.

| Table | Colonnes utiles |
|---|---|
| `organizationatlasorganization` | `id`, `uuid` (identifiant public), `same_as_id` (première fiche de la même organisation) |
| `organizationatlasdata` | `object_id` et `content_type_id` (à qui est la donnée), `data_type_id`, `source`, `value` |
| `organizationatlasdatatype` | `data_type` : `name`, `activity`, `legal-form`, `workforce`, `life`, ou un registre comme `siren` |
| `organizationatlasreferencecategory` | `name` vaut `Identifier` pour les registres |
| `organizationatlasaddress` | `organization_id`, `source`, `address` (`city`, `country_code`, `latitude`, `longitude`) |

La colonne `metadata` complète une donnée ou une adresse :

| Clé | Sens |
|---|---|
| `label` | Ce que veut dire un code, ou le nom du registre |
| `number` | Pour trier : la quantité, ou la borne basse d'une tranche comme « 250 à 499 » |
| `is_approximate` | La position est celle de la ville, ou a été arrondie. Ne dites pas que c'est l'adresse |
| `provider_headquarters` | L'adresse est un siège. `is_headquarters` ne désigne que le préféré |
| `read_on` | Le jour où le fait a été lu : sans date de début, il est certain à partir de ce jour |

## Règles

- **Désigner une organisation** hors de ces tables : le couple (registre, code), sans espaces ni ponctuation. Exemple : `siren` et `552032534`. Jamais le nom.
- **Lire ensemble** les fiches d'une même organisation : `coalesce(same_as_id, id)`. L'`uuid` à montrer est celui de la première.
- `source` dit qui parle. Des sources différentes peuvent se contredire le même jour : le lecteur choisit laquelle croire et doit la nommer.
- `valid_to` est le **dernier jour inclus**, alors que l'API donne le premier jour qui ne l'est plus : les requêtes ajoutent un jour.
- Une organisation sans `life` n'a pas de dates connues. Ne la montrez pas comme existante.
