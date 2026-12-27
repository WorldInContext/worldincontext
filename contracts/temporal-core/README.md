# Contrat SQL de `temporal-core`

Ce contrat décrit les colonnes que Django écrit et que Rust lit directement dans PostgreSQL. Il est versionné séparément du package Python : tout changement de sens ou de nom de colonne crée un dossier `v2`.

- [`v1/as_of.sql`](v1/as_of.sql) : la requête de référence.
- [`v1/fixtures.json`](v1/fixtures.json) : des cas synthétiques que chaque implémentation doit satisfaire. Les tests Python vérifient déjà que l'ORM et le SQL donnent le même résultat.

## Colonnes (version 1)

| Colonne | Type | Sens |
|---|---|---|
| `record_id` | `uuid` | Identité stable du fait, commune à toutes ses versions |
| `valid_from_earliest`, `valid_from_latest` | `date` | Limites, incluses, du premier jour de validité |
| `valid_to_earliest`, `valid_to_latest` | `date` | Limites, incluses, du premier jour où le fait n'est plus valide |
| `valid_from_precision`, `valid_to_precision` | `varchar(16)` | `day`, `month`, `year`, `decade`, `century`, `approximate`, `open` ou `unknown` |
| `valid_possible` | `daterange` | Calculée : jours où le fait est peut-être valide |
| `valid_certain` | `daterange` | Calculée : jours où le fait est certainement valide, éventuellement `empty` |
| `known_from`, `known_to` | `timestamptz` | Période pendant laquelle le système tenait cette version pour vraie ; `known_to` est nul pour la version courante |
| `known_range` | `tstzrange` | Calculée à partir des deux précédentes |
| `published_on` | `date` | Jour de publication par la source, si connu |

## Règles

- Tous les intervalles sont semi-ouverts : `[début, fin)`.
- `open` signifie qu'il n'y a pas de borne ; `unknown`, qu'on ne la connaît pas. Les deux ont des dates nulles : il faut lire la précision pour les distinguer.
- Si une borne est `unknown`, `valid_certain` est vide, par prudence.
- Pour un même `record_id`, deux versions tenues pour vraies au même instant ne peuvent pas être certainement valides le même jour. PostgreSQL le garantit. Elles peuvent en revanche être toutes deux *possibles*, par exemple pendant une année de transition incertaine : le lecteur doit accepter plusieurs lignes.
- Les dates suivent le calendrier grégorien proleptique, de l'an 1 à l'an 9999.
- Une ligne dont `known_range` est vide a été remplacée dans la transaction qui l'a créée : elle n'a jamais été visible.
