# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Première version : travaux versionnés, lieux, sources et types de montants, avec leur administration.
- Nature de chaque source : travaux, autres achats publics ou subventions.
- Entreprises retenues pour les travaux, avec leur code dans un registre officiel.
- `WorkLoader` et `PlaceLoader` : enregistrent et révisent les travaux et les lieux d'une source externe.
- Recherche dans les titres sans tenir compte des accents ni de la ponctuation.
- Contrat SQL version 1.
