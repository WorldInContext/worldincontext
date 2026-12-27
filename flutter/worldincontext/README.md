# Application WorldInContext

La carte du monde à une date. Seuls les territoires que l'API autorise s'ouvrent ; leur fiche donne chaque chiffre avec sa source. L'application ne parle qu'à [l'API Rust](../../rust/worldincontext-api/), jamais à Django.

> **L'application n'a pas encore d'écran de connexion.** Utilisez-la sur votre machine uniquement, avec une API sans authentification (`AUTH=off`).

## Lancer

Pour lancer tout le produit sans rien installer d'autre que Docker, voir [`docker`](../../docker/README.md). Sinon :

Préparez la base de démonstration comme dans [`python/backoffice`](../../python/backoffice/), puis, depuis la racine du dépôt :

```sh
export DATABASE_URL=postgres://postgres:postgres@localhost/worldincontext
export ALLOWED_ORIGINS=http://localhost:8090    # nécessaire pour la version web
AUTH=off cargo run --manifest-path rust/Cargo.toml -p worldincontext-api
```

Dans un autre terminal :

```sh
cd flutter/worldincontext
flutter run -d chrome --web-port 8090    # ou -d linux, -d macos, -d windows
```

`--dart-define=API_URL=https://…` choisit une autre adresse que `http://127.0.0.1:8080`. Sur l'émulateur Android, votre machine est `http://10.0.2.2:8080`.

Pour une version web qui ne télécharge rien chez Google, ajoutez `--no-web-resources-cdn` à `flutter build web`. La police Roboto est incluse ; un caractère qu'elle n'a pas serait encore cherché sur Google Fonts.

## Apparence

Le bouton **Apparence** choisit clair, sombre ou système, un thème, les deux couleurs, l'arrondi et les bordures. Le choix est gardé sur l'appareil.

Pour ajouter un thème, complétez la liste `themes` de [`config.dart`](lib/src/config.dart) : aucun écran n'est à modifier. Voir [`flutter-workspace-kit`](../flutter-workspace-kit/#créer-un-thème).

## Tests

```sh
flutter test
```

`test/fixtures` contient de vraies réponses de l'API. `contract_test.dart` les compare à [`openapi.json`](../../contracts/worldincontext/v1/openapi.json) : si le contrat change, il échoue jusqu'à ce qu'elles soient enregistrées de nouveau.

## Limites de cette version

- Les contours de démonstration sont dessinés à la main.
- L'API ne dit pas quelles dates ont des données : les raccourcis 1980 et 2020 sont écrits dans `config.dart`.
- L'interface est en français, avec un seul domaine, la population.
- Les paquets ne sont pas signés pour les magasins d'applications.

## Licence

Apache 2.0. La police Roboto est aussi sous licence Apache 2.0.
