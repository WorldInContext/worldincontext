# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Première version : territoires, noms, codes, types, contours et relations versionnés, perspectives déclarées et administration.
- Contrat SQL version 1.
- Chaque ligne garde son auteur et ses dates, avec l'`AuditMixin` de django-boosted.
- Administration enrichie avec django-boosted : corriger, retirer et consulter les versions d'un fait.
- Chargement des faits d'une source externe (`TerritoryLoader`), réunion des territoires que deux sources avaient d'abord séparés, et calcul des reprises de territoire (`find_takeovers`).
