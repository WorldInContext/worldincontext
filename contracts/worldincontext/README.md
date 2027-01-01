# Contrat de l'API de WorldInContext

- [`v1/openapi.json`](v1/openapi.json) : l'API que consomme Flutter. Il est produit par le code Rust.
- [`v1/catalog.toml`](v1/catalog.toml) : les requêtes du produit. La carte, la couverture et les mandats réutilisent le SQL des contrats voisins sans le copier.
- [`v1/manifest.json`](v1/manifest.json) : les colonnes lues, exportées par Django.

Les deux derniers suivent les [formats du pont Django/Rust](../django-rust-bridge/README.md).

## Conventions entre Django et Rust

- **Clé d'un territoire :** dans la couverture, les indicateurs et les mandats, `subject_kind` vaut `territory` et `subject_key` est l'UUID du territoire, en minuscules. Un code comme `FRA` ne convient pas, car il peut changer de territoire avec le temps.
- **Domaine d'un chiffre :** dans la couverture et les règles de sources, `domain` est le code de l'indicateur, ou `government` pour les mandats. Chaque indicateur a donc ses propres jours, ses propres trous et son propre ordre des sources.
- **Indicateur publié :** l'API ne connaît que ceux dont l'affichage (`IndicatorDisplay`) est publié et qui ont au moins un chiffre, et donne leur nom, leur unité et leurs couleurs. Ni Rust ni Flutter ne contiennent le code d'un indicateur.
- **Code d'un jeu de données :** `Dataset.code` (couverture) est égal à `Source.code` (indicateurs ou mandats). L'API ne montre un chiffre ou un dirigeant que si sa source est publiée pour ce domaine, ce territoire et ce jour. Un chiffre dont la source n'a pas de jeu de données de même code reste donc caché.
- **Référence :** `SourceRule` (couverture) classe les sources par domaine et par territoire. L'API met en premier la source la mieux classée qui a un chiffre ce jour-là, avec `role` à `reference`. Elle montre toujours les autres après. La carte colore un territoire avec ce premier chiffre, s'il est un total dans l'unité choisie pour l'indicateur.
- **Rang :** un territoire est comparé à ceux de la même carte, avec les chiffres de cette carte. Le 1er a le chiffre le plus élevé, qui n'est pas toujours le meilleur. Un chiffre fini depuis plus de dix ans n'a pas de rang.
- **Total et parts :** un chiffre sans `dimensions` est un total. Ses parts ont une dimension, comme `{"public-function": "health"}`, et viennent après lui dans la même source. `/v1/indicators` donne le nom de chaque dimension et de ses valeurs.
- **Fraîcheur :** le code d'une source est aussi celui de son import. Toute réponse qui cite une source donne son code, et `/v1/freshness` dit pour chacun quand la source a été lue, jusqu'à quel jour elle va, et la date de la copie si elle ne répondait pas. Les frontières et les points des lieux ne gardent que le texte qui cite leur source : il se retrouve dans `citations`. L'application l'écrit à côté de ce qu'elle montre, sans connaître aucune source : une nouvelle source n'a rien à ajouter.
- **Dernier chiffre connu :** quand toutes les données d'un territoire sont plus anciennes que la date, sa fiche donne les dernières. La carte aussi, sauf pour un indicateur dont l'affichage a `keeps_last` à faux, comme une épidémie.
- **Chiffre d'un seul jour :** une population au 1er janvier reste montrée jusqu'au chiffre suivant de sa série, un an au plus, avec `is_earlier`. `publish` déclare les mêmes jours comme couverts ; [`v1/figures.sql`](v1/figures.sql) applique la même règle.

La fonction `publish` de [`python/backoffice`](../../python/backoffice/) respecte ces règles.

## Mettre à jour les fichiers produits

```sh
(cd python/backoffice && python manage.py export_manifest ../../contracts/worldincontext/v1/catalog.toml)
(cd rust && cargo run -p worldincontext-api -- openapi > ../contracts/worldincontext/v1/openapi.json)
```

La CI échoue si l'un des deux n'est pas à jour.
