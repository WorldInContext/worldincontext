# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Première version : événements versionnés, lieux, catégories et sources, avec leur administration.
- `EventLoader` et `PlaceLoader` : enregistrent et révisent les événements et les lieux d'une source externe.
- `code` et `part_of` : relient un événement à un plus large de la même source, comme une bataille à sa guerre.
- Contrat SQL version 1.
