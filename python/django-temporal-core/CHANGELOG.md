# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Administration traduite en français. L’anglais reste la langue par défaut.
- Première version : validité et connaissance, dates partielles, corrections, changements, retraits et requêtes `as_of`.
- Contrat SQL version 1.
- Fonctionne avec toutes les bases de Django, sans fonction propre à PostgreSQL.
- Chaque ligne garde son auteur et ses dates, avec l'`AuditMixin` de django-boosted.
- Administration enrichie avec django-boosted : corriger, retirer et consulter les versions d'un fait.
- `VersionLoader`, base commune des imports de faits versionnés.
- `bulk_create` rend les objets réutilisables quand il échoue, comme `save`.
- `Source`, la table commune à toutes les bibliothèques qui enregistrent ce que disent des sources, et `ReferenceAdmin`.
- `Place` et `PlaceLoader`, les lieux communs aux bibliothèques qui situent leurs faits.
