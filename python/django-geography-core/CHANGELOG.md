# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Administration traduite en français. L’anglais reste la langue par défaut.
- Première version : territoires, noms, codes, types, contours et relations versionnés, perspectives déclarées et administration.
- Contrat SQL version 1.
- `Perspective.by_parent`, pour les perspectives qui ont trop de contours pour une seule carte, et contours limités aux parties d'un territoire dans `map.sql`.
- Chaque ligne garde son auteur et ses dates, avec l'`AuditMixin` de django-boosted.
- Administration enrichie avec django-boosted : corriger, retirer et consulter les versions d'un fait.
- Chargement des faits d'une source externe (`TerritoryLoader`), réunion des territoires que deux sources avaient d'abord séparés, et calcul des reprises de territoire (`find_takeovers`).
- Emblèmes : drapeaux et blasons datés (`TerritoryEmblem`), images avec leur auteur et leur licence (`EmblemImage`), et leur chargement.
