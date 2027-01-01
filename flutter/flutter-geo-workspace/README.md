# flutter-geo-workspace

Une carte dont seuls certains éléments s'ouvrent, et un curseur temporel. Les couleurs viennent du thème de [`flutter-workspace-kit`](../flutter-workspace-kit/). La carte est dessinée par [`flutter_map`](https://pub.dev/packages/flutter_map).

La bibliothèque ne décide pas de ce qui est disponible ni du tracé des frontières : elle affiche ce que l'application lui donne.

## Démarrage

```dart
GeoMap(
  features: [
    MapFeature(
      id: 'north',
      label: 'Secteur nord',
      shape: GeoShape.fromGeoJson(geometry),
      enabled: true, // cliquable
    ),
  ],
  selectedId: opened,
  onSelected: open,
);

TimeCursor(
  day: day,
  firstDay: DateTime.utc(1950),
  lastDay: DateTime.utc(2026, 12, 31),
  bookmarks: const [1980, 2020],
  format: formatDay,
  onChanged: goTo, // quand le curseur est relâché ou l'année validée
);
```

- Un élément qui ne s'ouvre pas reste visible, et le clic ne fait rien.
- `marks` pose des repères avec un nombre. Ceux qui se toucheraient n'en font qu'un, qui zoome quand on le choisit ; les autres appellent `onMarkSelected`. Des repères posés exactement au même point, comme les œuvres d'un musée, ne se séparent jamais : ils appellent `onPlaceSelected`. Avec `color`, plusieurs sujets se distinguent sur la même carte, et un groupe qui en réunit plusieurs a un anneau de leurs couleurs.
- `lines` dessine des lignes, par exemple des routes. Elles ne se choisissent pas et laissent cliquer ce qui est dessous.
- `color` remplit un élément d'une autre couleur que celle du thème, par exemple avec la `ColorScale` de `flutter-workspace-kit`. Son contour reste celui du thème, et l'élément choisi se reconnaît à son contour épais.
- `uncertain` dessine le contour en pointillés.
- Un lecteur d'écran ne peut pas lire une carte : donnez aussi les éléments dans une liste.
- Les textes sont en anglais par défaut. `GeoMapLabels` et `TimeCursorLabels` les remplacent.

## Couleurs

`MapStyle` calcule l'eau, les territoires et les contours à partir du thème, en clair comme en sombre. Pour en choisir une, ajoutez une extension au thème :

```dart
theme.copyWith(
  extensions: [
    (tokens) => MapStyle.from(tokens).copyWith(water: const Color(0xFF0B2233)),
  ],
);
```

## Limites de cette version

- Pas de tuiles ni de comparaison entre deux dates.
- Les lignes d'un `MapFeature` ne sont pas dessinées : donnez-les à `lines`.
- Projection Web Mercator : les surfaces proches des pôles paraissent trop grandes.

## Licence

Apache 2.0.
