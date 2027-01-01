# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Administration traduite en français. L’anglais reste la langue par défaut.
- Première version : liens versionnés entre deux parties, avec ou sans valeur, types de liens et sources, avec leur administration.
- `LinkLoader` : enregistre et révise les liens d'une source externe.
- Contrat SQL version 1.
- `Kind.keeps_each_last` : chaque lien garde sa dernière valeur connue, comme la fortune d'une personne, au lieu de la seule dernière période du groupe.
