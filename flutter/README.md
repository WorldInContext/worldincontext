# Flutter

| Package | Rôle |
|---|---|
| [`flutter-workspace-kit`](flutter-workspace-kit/) | Thèmes calculés à partir de deux couleurs, widgets et mises en page avec variantes |

Les bibliothèques sont réutilisables et ne dépendent jamais du produit.

## Développer

Il faut [Flutter](https://docs.flutter.dev/get-started/install) 3.50. Les packages forment un *workspace* Dart : une seule commande installe les dépendances de tous.

```sh
cd flutter
flutter pub get
dart format . && flutter analyze
(cd flutter-workspace-kit && flutter test)
(cd flutter-workspace-kit/example && flutter test)
```
