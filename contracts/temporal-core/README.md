# Contrat SQL de `temporal-core`

Ce contrat décrit les colonnes que Django écrit et que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom de colonne crée un dossier `v2`.

- [`v1/as_of.sql`](v1/as_of.sql) : la requête de référence, sans fonction propre à une base.
- [`v1/fixtures.json`](v1/fixtures.json) : des cas synthétiques que chaque implémentation doit satisfaire. Les tests Python vérifient déjà que l'ORM et le SQL donnent le même résultat.

## Colonnes (version 1)

| Colonne | Type | Sens |
|---|---|---|
| `record_id` | `uuid` | Identité stable du fait, commune à toutes ses versions |
| `valid_from_earliest`, `valid_from_latest` | `date` | Limites, incluses, du premier jour de validité |
| `valid_to_earliest`, `valid_to_latest` | `date` | Limites, incluses, du premier jour où le fait n'est plus valide |
| `valid_from_precision`, `valid_to_precision` | `varchar(16)` | `day`, `month`, `year`, `decade`, `century`, `approximate`, `open` ou `unknown` |
| `known_from`, `known_to` | horodatage avec fuseau | Période pendant laquelle le système tenait cette version pour vraie ; `known_to` est nul pour la version courante |
| `published_on` | `date` | Jour de publication par la source, si connu |

## Règles

- Tous les intervalles sont semi-ouverts : `[début, fin)`.
- Un fait est *peut-être* valide un jour donné entre `valid_from_earliest` et `valid_to_latest`. Il l'est *certainement* entre `valid_from_latest` et `valid_to_earliest`. Une date nulle signifie qu'il n'y a pas de limite de ce côté.
- `open` signifie qu'il n'y a pas de borne ; `unknown`, qu'on ne la connaît pas. Les deux ont des dates nulles : il faut lire la précision pour les distinguer.
- Si une borne est `unknown`, le fait n'est certainement valide aucun jour, par prudence.
- Pour un même `record_id`, deux versions tenues pour vraies au même instant ne peuvent pas être certainement valides le même jour. `django-temporal-core` le vérifie à l'écriture ; la base seule ne l'empêche pas, donc aucun autre programme ne doit écrire dans ces tables. Elles peuvent en revanche être toutes deux *possibles*, par exemple pendant une année de transition incertaine : le lecteur doit accepter plusieurs lignes.
- Les dates suivent le calendrier grégorien proleptique, de l'an 1 à l'an 9999.
- Une ligne dont `known_from` égale `known_to` a été remplacée dans la transaction qui l'a créée : elle n'a jamais été visible.

## Sources

La table `django_temporal_core_source` décrit les jeux de données publiés, quel que soit leur sujet. Les tables de faits y renvoient avec `source_id`.

| Colonne | Sens |
|---|---|
| `code` | Identifiant stable, unique tous sujets confondus |
| `name`, `publisher`, `url`, `license` | De quoi la citer : certaines licences l'exigent. `url` et `license` sont vides si on ne les connaît pas |
| `note` | Ce qu'un lecteur doit savoir, comme ce que la source laisse de côté. Souvent vide |
| `is_published` | Faux si un administrateur l'a masquée : ne jamais montrer ce qu'elle dit |

Pour lister les sources d'un sujet, ne garder que celles auxquelles ses faits renvoient.

## Lieux

La table `django_temporal_core_place` situe les faits, quel que soit leur sujet.

| Colonne | Sens |
|---|---|
| `scheme`, `code` | Registre et code du lieu : uniques ensemble |
| `name` | Vide si on ne le connaît pas encore |
| `level` | Sa précision, comme `municipality` ou `county`. Vide si le registre ne la donne pas |
| `latitude`, `longitude` | WGS 84, les deux ou aucune. Ne sert qu'à placer un repère |
| `area_km2` | Distingue une ville d'un pays. Nulle si on ne la connaît pas |
| `citation` | Source du nom et du point, à montrer avec les repères |

Un registre peut avoir des dizaines de milliers de lieux : partir des faits d'un sujet, ne pas lire toute la table.

## Colonnes d'audit

Les tables ont aussi `created_by`, `created_at`, `updated_by` et `updated_at`. Elles servent au suivi interne et ne font pas partie du contrat : `created_by` et `updated_by` désignent des utilisateurs. Un lecteur ne doit ni les utiliser ni les publier.
