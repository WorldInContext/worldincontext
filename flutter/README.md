# Flutter

| Package | Rôle |
|---|---|
| [`worldincontext`](worldincontext/) | L'application : la carte du monde à une date, et les fiches avec leurs sources |
| [`flutter-workspace-kit`](flutter-workspace-kit/) | Thèmes calculés à partir de deux couleurs, widgets et mises en page avec variantes |
| [`flutter-geo-workspace`](flutter-geo-workspace/) | Carte de territoires cliquables et curseur temporel |
| [`flutter-api-sdk`](flutter-api-sdk/) | Client d'API JSON : erreurs, annulation, délai et ETag |

Les trois bibliothèques sont réutilisables et ne dépendent jamais du produit.

## Développer

Il faut [Flutter](https://docs.flutter.dev/get-started/install) 3.50. Les packages forment un *workspace* Dart : une seule commande installe les dépendances de tous.

```sh
cd flutter
flutter pub get
dart format . && flutter analyze
(cd flutter-api-sdk && dart test)
for package in flutter-workspace-kit flutter-workspace-kit/example flutter-geo-workspace worldincontext; do
  (cd $package && flutter test)
done
```

La CI lance les tests et compile les versions web, Linux et Android. Les versions Windows, macOS et iOS sont en pause : lancez-les à la main dans l'onglet **Actions**, avec **flutter** puis **Run workflow**.
