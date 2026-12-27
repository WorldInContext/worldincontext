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

  for (final theme in WorkspaceThemes.all) {
    for (final mode in [ThemeMode.light, ThemeMode.dark]) {
      testWidgets('what opens is readable: ${theme.id}, ${mode.name}', (
        tester,
      ) async {
        // Tall enough to show everything: the contrast of a text cut by a scroll is misread.
        tester.view
          ..physicalSize = const Size(400, 6000)
          ..devicePixelRatio = 1;
        addTearDown(tester.view.reset);
        final semantics = tester.ensureSemantics();
        final controller = ThemeController(
          themes: WorkspaceThemes.all,
          settings: ThemeSettings(themeId: theme.id, mode: mode),
        );
        await tester.pumpWidget(Gallery(controller: controller));

        for (final (name, close) in [
          ('Modal', 'Cancel'),
          ('Confirmation', 'Cancel'),
          ('Drawer: start', 'Apply'),
          ('Drawer: bottom', 'Apply'),
          ('Menu', 'Rename'),
          ('Toast: success', null),
          ('Published on', 'Cancel'),
          ('Send', null),
        ]) {
          final opener = find.text(name);
          await tester.ensureVisible(opener);
          await tester.pumpAndSettle();
          await tester.tap(opener);
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull, reason: name);
          await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
          await expectLater(
            tester,
            meetsGuideline(textContrastGuideline),
            reason: name,
          );
          if (close != null) {
            await tester.tap(find.text(close));
            await tester.pumpAndSettle();
          }
          // Lets the messages leave before the next one.
          await tester.pump(const Duration(seconds: 6));
          await tester.pumpAndSettle();
        }
        expect(find.text('3 fields to correct'), findsOneWidget);
        semantics.dispose();
      });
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
