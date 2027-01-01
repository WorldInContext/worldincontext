import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_geo_workspace/src/mark.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

GeoShape square(num west, num south, num size) => GeoShape.fromGeoJson({
  'type': 'Polygon',
  'coordinates': [
    [
      [west, south],
      [west + size, south],
      [west + size, south + size],
      [west, south + size],
      [west, south],
    ],
  ],
});

Future<void> show(WidgetTester tester, Widget child) => tester.pumpWidget(
  MaterialApp(
    theme: WorkspaceThemes.atlas.data(Brightness.light),
    home: Scaffold(body: child),
  ),
);

void main() {
  // Side by side: the first is on the left half of the screen, the second on the right.
  final features = [
    MapFeature(id: 'closed', label: 'Closed', shape: square(-10, 0, 10)),
    MapFeature(
      id: 'open',
      label: 'Open',
      shape: square(0, 0, 10),
      enabled: true,
    ),
  ];
  const left = Offset(330, 290);
  const right = Offset(470, 290);

  testWidgets('only a feature that is enabled can be chosen', (tester) async {
    final chosen = <String>[];
    await show(tester, GeoMap(features: features, onSelected: chosen.add));
    await tester.pumpAndSettle();

    Future<void> tap(Offset position) async {
      await tester.tapAt(position);
      await tester.pump(kDoubleTapTimeout);
    }

    await tap(left);
    await tap(const Offset(20, 20));
    expect(chosen, isEmpty);
    await tap(right);
    expect(chosen, ['open']);
  });

  testWidgets('an area leaves what is under it to be chosen', (tester) async {
    final chosen = <String>[];
    await show(
      tester,
      GeoMap(
        features: features,
        areas: [
          for (final feature in features)
            MapArea(shape: feature.shape, color: const Color(0x40FF0000)),
        ],
        onSelected: chosen.add,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(PolygonLayer<MapArea>), findsOneWidget);
    await tester.tapAt(right);
    await tester.pump(kDoubleTapTimeout);
    expect(chosen, ['open']);
  });

  testWidgets('lines leave what is under them to be chosen', (tester) async {
    final chosen = <String>[];
    await show(
      tester,
      GeoMap(
        features: features,
        lines: [
          MapLine(
            shape: GeoShape.fromGeoJson(const {
              'type': 'LineString',
              'coordinates': [
                [-10, 5],
                [10, 5],
              ],
            }),
            color: const Color(0xFFFF0000),
            width: 200,
          ),
        ],
        onSelected: chosen.add,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(PolylineLayer), findsNWidgets(2)); // with the grid
    await tester.tapAt(right);
    await tester.pump(kDoubleTapTimeout);
    expect(chosen, ['open']);
  });

  testWidgets('the pointer shows what can be chosen', (tester) async {
    await show(tester, GeoMap(features: features, onSelected: (_) {}));
    await tester.pumpAndSettle();
    final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
    await mouse.addPointer(location: Offset.zero);
    MouseCursor? cursor() =>
        RendererBinding.instance.mouseTracker.debugDeviceActiveCursor(1);

    await mouse.moveTo(right);
    await tester.pumpAndSettle();
    expect(cursor(), SystemMouseCursors.click);
    await mouse.moveTo(left);
    await tester.pumpAndSettle();
    expect(cursor(), isNot(SystemMouseCursors.click));
  });

  testWidgets('a small island is only drawn once zoomed in', (tester) async {
    int drawn() => tester
        .widget<PolygonLayer<MapFeature>>(find.byType(PolygonLayer<MapFeature>))
        .polygons
        .length;
    final shapes = [square(-60, -30, 60), square(0, 0, 0.1)];
    await show(
      tester,
      GeoMap(
        features: [
          MapFeature(
            id: 'mainland',
            label: 'Mainland',
            shape: GeoShape(
              polygons: [for (final shape in shapes) ...shape.polygons],
            ),
          ),
          // All of it is small: it stays.
          MapFeature(id: 'island', label: 'Island', shape: shapes.last),
        ],
        onSelected: (_) {},
      ),
    );
    await tester.pumpAndSettle();
    expect(drawn(), 2);
    for (var zoom = 0; zoom < 8; zoom++) {
      await tester.tap(find.bySemanticsLabel('Zoom in'));
      await tester.pumpAndSettle();
    }
    expect(drawn(), 3);
    await tester.tap(find.bySemanticsLabel('Show everything'));
    await tester.pumpAndSettle();
    expect(drawn(), 2);
  });

  testWidgets('the view goes to the first features, then stays', (
    tester,
  ) async {
    MapCamera camera() =>
        MapCamera.of(tester.element(find.byType(PolygonLayer<MapFeature>)));
    await show(tester, GeoMap(features: const [], onSelected: (_) {}));
    await tester.pumpAndSettle();
    final world = camera().zoom;

    await show(tester, GeoMap(features: features, onSelected: (_) {}));
    await tester.pumpAndSettle();
    final near = camera().zoom;
    expect(near, greaterThan(world));

    await tester.tap(find.bySemanticsLabel('Zoom in'));
    await tester.pumpAndSettle();
    expect(camera().zoom, near + 1);

    await show(tester, GeoMap(features: [features.first], onSelected: (_) {}));
    await tester.pumpAndSettle();
    expect(camera().zoom, near + 1);
  });

  testWidgets('the whole world is shown in a map that is higher', (
    tester,
  ) async {
    final world = [
      for (final (west, south) in [(-180, -89.9), (170, 70)])
        MapFeature(id: '$west', label: '', shape: square(west, south, 10)),
    ];
    await show(tester, GeoMap(features: world, onSelected: (_) {}));
    await tester.pumpAndSettle();
    final camera = MapCamera.of(
      tester.element(find.byType(PolygonLayer<MapFeature>)),
    );
    expect(camera.zoom, lessThan(2));
  });

  testWidgets('the view goes to another place when it changes', (tester) async {
    MapCamera camera() =>
        MapCamera.of(tester.element(find.byType(PolygonLayer<MapFeature>)));
    Future<void> showIn(Object? place, List<MapFeature> features) async {
      await show(
        tester,
        GeoMap(features: features, place: place, onSelected: (_) {}),
      );
      await tester.pumpAndSettle();
    }

    await showIn(null, features);
    final whole = camera().zoom;
    // Nothing to show yet: the view waits.
    await showIn('town', const []);
    expect(camera().zoom, whole);
    final town = MapFeature(id: 'a', label: 'A', shape: square(4, 4, 0.1));
    await showIn('town', [town]);
    expect(camera().zoom, greaterThan(8));
    expect(camera().center.longitude, closeTo(4.05, 0.1));
    await showIn(null, features);
    expect(camera().zoom, whole);
  });

  group('marks', () {
    MapMark mark(String id, double longitude, {int count = 1}) =>
        MapMark(id: id, label: id, point: LatLng(5, longitude), count: count);

    test('close to each other are one group, on the highest count', () {
      List<List<String>> groups(double zoom) => [
        for (final group in groupMarks(
          [mark('a', -9), mark('b', -8, count: 5), mark('c', 60)],
          zoom: zoom,
          distance: 56,
        ))
          [for (final mark in group.marks) mark.id],
      ];
      expect(groups(3), [
        ['b', 'a'],
        ['c'],
      ]);
      expect(groups(8), hasLength(3));
    });

    test('every mark is in one group, and the groups do not touch', () {
      final marks = [
        for (var index = 0; index < 5000; index++)
          mark('$index', index * 0.618 % 1 * 300 - 150, count: index % 7 + 1),
      ];
      final groups = groupMarks(marks, zoom: 4, distance: 56);
      expect(
        groups.expand((group) => group.marks).toSet(),
        hasLength(marks.length),
      );
      expect(
        groups.fold(0, (sum, group) => sum + group.count),
        marks.fold(0, (sum, mark) => sum + mark.count),
      );
      final places = [
        for (final group in groups)
          const Epsg3857().latLngToOffset(group.marks.first.point, 4).dx,
      ]..sort();
      for (var index = 1; index < places.length; index++) {
        expect(places[index] - places[index - 1], greaterThanOrEqualTo(56));
      }
    });

    testWidgets('a group zooms in until a mark can be chosen', (tester) async {
      final chosen = <String>[];
      await show(
        tester,
        GeoMap(
          features: features,
          onSelected: chosen.add,
          marks: [mark('a', -5), mark('b', -4.9, count: 2)],
          onMarkSelected: chosen.add,
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.bySemanticsLabel('b + 1, 3'));
      await tester.pumpAndSettle();
      expect(chosen, isEmpty);
      await tester.tap(find.bySemanticsLabel('a, 1'));
      await tester.pumpAndSettle();
      expect(chosen, ['a']);
    });

    testWidgets('the marks of a single point are given together', (
      tester,
    ) async {
      final chosen = <String>[], places = <List<String>>[];
      await show(
        tester,
        GeoMap(
          features: features,
          onSelected: chosen.add,
          marks: [mark('c', 9), mark('b', -5), mark('a', -5, count: 2)],
          onMarkSelected: chosen.add,
          onPlaceSelected: (marks) =>
              places.add([for (final mark in marks) mark.id]),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.bySemanticsLabel('a + 1, 3'));
      await tester.pumpAndSettle();
      // In the order of the map, and not by their numbers.
      expect(places, [
        ['b', 'a'],
      ]);
      expect(chosen, isEmpty);

      // They stay together at the last zoom.
      final map = tester.element(find.byType(MarkLayer));
      MapController.of(map).move(const LatLng(5, -5), 12);
      await tester.pumpAndSettle();
      await tester.tap(find.bySemanticsLabel('b + 1, 3'));
      expect(places, hasLength(2));
    });

    testWidgets('an icon takes the place of the number 1 only', (tester) async {
      MapMark drawn(String id, double longitude, {int count = 1}) => MapMark(
        id: id,
        label: id,
        point: LatLng(5, longitude),
        count: count,
        icon: Icons.star,
      );
      await show(
        tester,
        GeoMap(
          features: features,
          onSelected: (_) {},
          marks: [drawn('a', -9), drawn('b', 9, count: 2)],
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byIcon(Icons.star), findsOneWidget);
      expect(find.text('1'), findsNothing);
      expect(find.text('2'), findsOneWidget);
    });

    testWidgets('a group says which subjects it is about', (tester) async {
      const red = Color(0xFF9A3412), blue = Color(0xFF0369A1);
      MapMark coloured(String id, double longitude, Color color) =>
          MapMark(id: id, label: id, point: LatLng(5, longitude), color: color);
      final marks = [
        coloured('a', -5, red),
        coloured('b', -4.9, blue),
        coloured('c', 9, red),
      ];
      final groups = groupMarks(marks, zoom: 3, distance: 56);
      expect(
        [for (final group in groups) group.colors],
        [
          {red, blue},
          {red},
        ],
      );
      await show(
        tester,
        GeoMap(features: features, onSelected: (_) {}, marks: marks),
      );
      await tester.pumpAndSettle();
      final fills = [
        for (final box in tester.widgetList<DecoratedBox>(
          find.descendant(
            of: find.byType(MarkLayer),
            matching: find.byType(DecoratedBox),
          ),
        ))
          (box.decoration as BoxDecoration).color,
      ];
      expect(fills, contains(red));
      // Neither of the two would be right alone.
      expect(fills, isNot(contains(blue)));
    });
  });

  test('outlines are visible in every theme', () {
    for (final theme in WorkspaceThemes.all) {
      for (final brightness in Brightness.values) {
        final style = MapStyle.from(theme.tokens(brightness));
        for (final line in [
          style.landBorder,
          style.openBorder,
          style.selectedBorder,
        ]) {
          expect(
            contrastRatio(line, style.water),
            greaterThanOrEqualTo(3),
            reason: '${theme.id} $brightness',
          );
        }
      }
    }
  });

  testWidgets('a theme can choose the colours of the map', (tester) async {
    const water = Color(0xFF123456);
    final theme = WorkspaceThemes.atlas.copyWith(
      extensions: [(tokens) => MapStyle.from(tokens).copyWith(water: water)],
    );
    late MapStyle style;
    await tester.pumpWidget(
      MaterialApp(
        theme: theme.data(Brightness.light),
        home: Builder(
          builder: (context) {
            style = MapStyle.of(context);
            return const SizedBox();
          },
        ),
      ),
    );
    expect(style.water, water);
  });

  group('TimeCursor', () {
    late List<DateTime> chosen;

    Future<void> showCursor(WidgetTester tester, DateTime day) {
      chosen = [];
      return show(
        tester,
        TimeCursor(
          day: day,
          firstDay: DateTime.utc(1950, 3),
          lastDay: DateTime.utc(2026, 12, 27),
          bookmarks: const [1980],
          format: (day) => day.toIso8601String().substring(0, 10),
          onChanged: chosen.add,
        ),
      );
    }

    testWidgets('gives a day once the slider is released', (tester) async {
      await showCursor(tester, DateTime.utc(1990, 10, 3));
      expect(find.text('1990-10-03'), findsOneWidget);

      final slider = tester.getCenter(find.byType(Slider));
      final finger = await tester.startGesture(slider);
      await finger.moveBy(const Offset(60, 0));
      await tester.pump();
      expect(chosen, isEmpty);
      await finger.up();
      await tester.pump();
      expect(chosen.single.isUtc, isTrue);
      expect(chosen.single, DateTime.utc(chosen.single.year));
      expect(chosen.single.year, greaterThan(1990));
    });

    testWidgets('moves by a year, to a bookmark, or with the keyboard', (
      tester,
    ) async {
      await showCursor(tester, DateTime.utc(1990));
      await tester.tap(find.bySemanticsLabel('Next year'));
      await tester.tap(find.bySemanticsLabel('Previous year'));
      await tester.tap(find.text('1980'));
      expect(chosen.map((day) => day.year), [1991, 1989, 1980]);

      Focus.of(
        tester.element(
          find.descendant(
            of: find.byType(Slider),
            matching: find.byType(CompositedTransformTarget),
          ),
        ),
      ).requestFocus();
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
      expect(chosen, hasLength(4));
    });

    testWidgets('stops at both ends', (tester) async {
      await showCursor(tester, DateTime.utc(2026, 6));
      await tester.tap(find.bySemanticsLabel('Next year'));
      expect(chosen, isEmpty);
      await showCursor(tester, DateTime.utc(1950, 3));
      await tester.tap(find.bySemanticsLabel('Previous year'));
      expect(chosen, isEmpty);
    });

    testWidgets('goes to the year typed, within the period', (tester) async {
      await showCursor(tester, DateTime.utc(1990));
      Future<void> type(String year) async {
        await tester.enterText(find.byType(TextField), year);
        await tester.testTextInput.receiveAction(TextInputAction.done);
        await tester.pump();
      }

      await type('2003');
      await type('12');
      await type('');
      expect(chosen, [DateTime.utc(2003), DateTime.utc(1950, 3)]);
      await tester.enterText(find.byType(TextField), '1977');
      FocusManager.instance.primaryFocus!.unfocus();
      await tester.pump();
      expect(chosen.last, DateTime.utc(1977));
    });

    testWidgets('gives any day from the calendar', (tester) async {
      await showCursor(tester, DateTime.utc(1990, 10, 3));
      await tester.tap(find.text('1990-10-03'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('17'));
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      expect(chosen, [DateTime.utc(1990, 10, 17)]);
    });
  });
}
