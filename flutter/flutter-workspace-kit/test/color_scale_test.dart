import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  test('a number equal to a limit is above it', () {
    final palette = WorkspaceThemes.atlas.tokens(Brightness.light).palette;
    final scale = ColorScale(palette, limits: [50, 60.5]);
    expect(scale.colors, hasLength(3));
    expect(scale.colorOf(-3), scale.colors[0]);
    expect(scale.colorOf(50), scale.colors[1]);
    expect(scale.colorOf(60.4), scale.colors[1]);
    expect(scale.colorOf(60.5), scale.colors[2]);
  });

  test('two sides meet at zero, wherever it is', () {
    final palette = WorkspaceThemes.atlas.tokens(Brightness.light).palette;
    const green = Color(0xFF2E9E5B);
    const red = Color(0xFFD9363E);
    List<Color> colors(List<num> limits) =>
        ColorScale(palette, limits: limits, high: green, low: red).colors;
    bool isRed(Color color) => color.r > color.g;

    final around = colors([-1, -0.5, 0.5, 1, 2, 3]);
    expect(around[2], palette.surface);
    expect(around.take(2).every(isRed), isTrue);
    expect(around.skip(3).any(isRed), isFalse);
    // No neutral colour when zero is a limit.
    final split = colors([-1, 0, 1]);
    expect(split.map(isRed), [true, true, false, false]);
    expect(split, isNot(contains(palette.surface)));
    // Without zero, the middle.
    expect(colors([10, 20])[1], palette.surface);
  });

  test('without a limit there is one colour', () {
    final palette = WorkspaceThemes.atlas.tokens(Brightness.light).palette;
    expect(ColorScale(palette, limits: []).colors, hasLength(1));
  });

  for (final theme in WorkspaceThemes.all) {
    for (final brightness in Brightness.values) {
      test('${theme.id} in ${brightness.name} separates every class', () {
        final palette = theme.tokens(brightness).palette;
        for (final (high, low) in [
          (null, null),
          (const Color(0xFF2E9E5B), null),
          (const Color(0xFF2E9E5B), const Color(0xFFD9363E)),
        ]) {
          final scale = ColorScale(
            palette,
            limits: [1, 2, 3, 4, 5, 6],
            high: high,
            low: low,
          );
          expect(scale.colors.toSet(), hasLength(7));
          if (low != null) continue;
          // Further and further from the page.
          final contrasts = [
            for (final color in scale.colors)
              contrastRatio(color, palette.surface),
          ];
          expect(contrasts, [...contrasts]..sort());
        }
      });
    }
  }

  testWidgets('the legend gives every limit, even in a small place', (
    tester,
  ) async {
    final theme = WorkspaceThemes.atlas;
    final palette = theme.tokens(Brightness.light).palette;
    for (final width in [120.0, 800.0]) {
      await tester.pumpWidget(
        MaterialApp(
          theme: theme.data(Brightness.light),
          home: Center(
            child: SizedBox(
              width: width,
              child: ScaleLegend(
                scale: ColorScale(palette, limits: [1000, 2000, 3000]),
                format: (limit) => 'from $limit',
              ),
            ),
          ),
        ),
      );
      expect(tester.takeException(), isNull);
      for (final limit in [1000, 2000, 3000]) {
        expect(find.text('from $limit'), findsOneWidget);
      }
    }
  });
}
