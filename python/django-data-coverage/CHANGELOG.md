# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Administration traduite en français. L’anglais reste la langue par défaut.
- Première version : jeux de données, couverture par sujet, domaine et période, règles d'ouverture, et leur administration avec `django-boosted`.
- `SourceRule` et `SourceRanking` : l'ordre de confiance des sources, par domaine et par sujet, et leur rôle.
- `missing_periods` et `CoverageGap` : trouver et lister ce qu'aucun jeu de données n'a publié.
- Un index par sujet, pour lire tout ce qui est connu d'un sujet sans donner le domaine.
- Contrat SQL version 1, avec des cas de test communs à Python et Rust.
- Les champs d'audit viennent de `django-temporal-core`. Une écriture sans utilisateur connu, comme celle d'un import, n'est plus attribuée au dernier utilisateur.
