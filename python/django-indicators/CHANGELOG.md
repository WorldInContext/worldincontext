# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Administration traduite en français. L’anglais reste la langue par défaut.
- Première version : indicateurs, unités, dimensions, méthodes, sources, sujets, séries et observations versionnées, avec leur administration.
- `compare_series` et `SeriesComparison` : comparer deux séries et suivre leurs écarts dans l'administration. `SamePopulation` déclare que deux populations décrites avec d'autres mots sont la même.
- `ObservationLoader` : enregistre et révise les chiffres d'une source externe, même avec 100 000 séries ; utilisable comme destination de `django-data-bridge`.
- `IndicatorDisplay` : comment une application montre un indicateur à ses lecteurs (publication, ordre, thème, nom, unité, décimales, échelle de couleurs, dernier chiffre gardé ou non), réglé dans l'administration.
- Contrat SQL version 1.
- Fonctionne avec toutes les bases de Django, sans fonction propre à PostgreSQL.
- Chaque ligne garde son auteur et ses dates, avec l'`AuditMixin` de django-boosted.
- Administration enrichie avec django-boosted : corriger, retirer et consulter les versions d'un fait.
