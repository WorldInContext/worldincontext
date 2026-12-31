# Contrat SQL de `events`

Ce contrat décrit les tables de `django-events` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée une nouvelle version. La requête du produit est [`events.sql`](../worldincontext/v1/events.sql) ; les tests de l'API l'exécutent.

## Tables (version 1)

Toutes portent le préfixe `django_events_`.

| Table | Colonnes utiles |
|---|---|
| `event` | `source_id`, `category_id`, `code`, `part_of`, `title`, `location`, `places`, `deaths`, `deaths_below`, `citation`, `note`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |
| `category` | `code`, `name`, `description`, `position` |

## Règles

- La table des lieux est commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#lieux). `places` y renvoie par `scheme` et `code`.
- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- `valid` va du premier jour de l'événement au lendemain du dernier. Une source ne donne souvent que l'année : les bornes « au plus tôt » et « au plus tard » le disent.
- **`deaths` est nul quand le nombre n'est pas connu.** Ne jamais afficher zéro à sa place. `deaths_below` est rempli quand la source dit seulement qu'il y en a eu moins que ce nombre.
- `deaths` compte les morts de tout l'événement. Ne pas l'attribuer à un de ses lieux, ni le répartir.
- Deux événements peuvent se recouvrir, comme une pandémie et une de ses vagues dans un pays : ne pas additionner leurs morts.
- `location` dit où, dans les mots de la source. `places` est la liste des `{"scheme", "code"}` des lieux reconnus dans ce texte. Elle peut être incomplète ou vide : montrer aussi `location`.
- `code` est l'identifiant de l'événement dans sa source, vide si elle n'en a pas. `part_of` est la liste des codes des événements plus larges de la même source, le plus parlant en premier. Ils peuvent manquer dans la table.
- Le point d'un lieu sert à placer un repère. Pour un pays ou une région, il est quelque part au milieu. `area_km2` distingue une ville d'un pays ; il est nul si la surface n'est pas connue.
- L'absence de ligne signifie que ce système n'a rien enregistré, pas qu'il ne s'est rien passé.

## Colonnes d'audit

`created_by`, `created_at`, `updated_by` et `updated_at` servent au suivi interne et ne font pas partie du contrat. Un lecteur ne doit ni les utiliser ni les publier.
