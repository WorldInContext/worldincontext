import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:workspace_kit_gallery/main.dart';

void main() {
  for (final theme in WorkspaceThemes.all) {
    for (final mode in [ThemeMode.light, ThemeMode.dark]) {
      for (final size in const [Size(1280, 900), Size(400, 800)]) {
        testWidgets('${theme.id}, ${mode.name}, ${size.width}', (tester) async {
          tester.view
            ..physicalSize = size
            ..devicePixelRatio = 1;
          addTearDown(tester.view.reset);
          final semantics = tester.ensureSemantics();
          final controller = ThemeController(
            themes: WorkspaceThemes.all,
            settings: ThemeSettings(themeId: theme.id, mode: mode),
          );
          await tester.pumpWidget(Gallery(controller: controller));

          expect(tester.takeException(), isNull);
          await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
          await expectLater(tester, meetsGuideline(textContrastGuideline));
          semantics.dispose();
        });
      }
    }
  }

  testWidgets('a change of radius is shown and can be forgotten', (
    tester,
  ) async {
    tester.view
      ..physicalSize = const Size(1280, 900)
      ..devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final controller = ThemeController(themes: WorkspaceThemes.all);
    await tester.pumpWidget(Gallery(controller: controller));

    controller.customize(radius: 21);
    await tester.pumpAndSettle();
    expect(find.text('Corners: 21'), findsOneWidget);

    await tester.tap(find.bySemanticsLabel('Forget my changes'));
    await tester.pumpAndSettle();
    expect(find.text('Corners: 8'), findsOneWidget);
  });
}
