import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'show.dart';

void main() {
  /// A page with one button that calls [open].
  Future<void> opener(
    WidgetTester tester,
    void Function(BuildContext context) open,
  ) async {
    await show(
      tester,
      Builder(
        builder: (context) =>
            ActionButton(label: 'Open', onPressed: () => open(context)),
      ),
    );
    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();
  }

  testWidgets('a window gives the result of its button', (tester) async {
    String? result;
    await opener(tester, (context) async {
      result = await showModal<String>(
        context,
        title: 'Window',
        builder: (_) => const Text('Body'),
        actions: (context) => [
          ActionButton(
            label: 'Save',
            onPressed: () => Navigator.pop(context, 'saved'),
          ),
        ],
      );
    });
    expect(find.text('Body'), findsOneWidget);
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(find.text('Body'), findsNothing);
    expect(result, 'saved');
  });

  testWidgets('a long window scrolls and keeps its buttons on the screen', (
    tester,
  ) async {
    await opener(
      tester,
      (context) => showModal<void>(
        context,
        title: 'Window',
        builder: (_) => const SizedBox(height: 3000),
        actions: (_) => [const ActionButton(label: 'Save', onPressed: null)],
      ),
    );
    expect(tester.takeException(), isNull);
    expect(find.text('Save').hitTestable(), findsOneWidget);
  });

  testWidgets('a window that must be answered ignores Escape', (tester) async {
    await opener(
      tester,
      (context) => showModal<void>(
        context,
        title: 'Window',
        dismissible: false,
        builder: (_) => const Text('Body'),
      ),
    );
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.tapAt(const Offset(5, 5));
    await tester.pumpAndSettle();
    expect(find.text('Body'), findsOneWidget);
    expect(find.bySemanticsLabel('Close'), findsNothing);
  });

  group('a confirmation', () {
    Future<List<bool>> ask(WidgetTester tester) async {
      final answers = <bool>[];
      await opener(tester, (context) async {
        answers.add(
          await confirm(
            context,
            title: 'Delete?',
            message: 'For ever.',
            confirmLabel: 'Delete',
            tone: Tone.danger,
          ),
        );
      });
      return answers;
    }

    testWidgets('is true after a yes', (tester) async {
      final answers = await ask(tester);
      await tester.tap(find.text('Delete'));
      await tester.pumpAndSettle();
      expect(answers, [true]);
    });

    testWidgets('is false after Escape', (tester) async {
      final answers = await ask(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(answers, [false]);
    });

    testWidgets('starts on cancel when it is dangerous', (tester) async {
      final answers = await ask(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(answers, [false]);
    });
  });

  for (final edge in DrawerEdge.values) {
    testWidgets('a drawer sticks to its side: ${edge.name}', (tester) async {
      await opener(
        tester,
        (context) => showDrawerPanel<void>(
          context,
          title: 'Drawer',
          edge: edge,
          builder: (_) => const Text('Body'),
        ),
      );
      final box = tester.getRect(find.byType(Panel));
      switch (edge) {
        case DrawerEdge.start:
          expect(box, const Rect.fromLTWH(0, 0, 380, 600));
        case DrawerEdge.end:
          expect(box, const Rect.fromLTWH(620, 0, 380, 600));
        case DrawerEdge.bottom:
          expect(box.bottom, 600);
          expect(box.center.dx, 500);
          expect(box.height, lessThan(300));
      }
      await tester.tapAt(
        edge == DrawerEdge.start ? const Offset(900, 20) : const Offset(20, 20),
      );
      await tester.pumpAndSettle();
      expect(find.text('Body'), findsNothing);
    });
  }

  testWidgets('a menu runs its entry, also in a submenu', (tester) async {
    final done = <String>[];
    await show(
      tester,
      MenuButton(
        label: 'Menu',
        entries: [
          MenuEntry('Rename', onPressed: () => done.add('rename')),
          MenuEntry(
            'Export',
            children: [MenuEntry('CSV', onPressed: () => done.add('csv'))],
          ),
        ],
      ),
    );
    await tester.tap(find.text('Menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Rename'));
    await tester.pumpAndSettle();
    expect(find.text('Rename'), findsNothing);

    await tester.tap(find.text('Menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Export'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('CSV'));
    await tester.pumpAndSettle();
    expect(done, ['rename', 'csv']);
  });

  testWidgets('a menu is used with the keyboard alone', (tester) async {
    final done = <String>[];
    await show(
      tester,
      MenuButton(
        label: 'Menu',
        entries: [
          const MenuEntry('Unavailable'),
          MenuEntry('One', onPressed: () => done.add('one')),
          MenuEntry('Two', onPressed: () => done.add('two')),
        ],
      ),
    );
    for (final key in [
      LogicalKeyboardKey.tab,
      LogicalKeyboardKey.enter,
      LogicalKeyboardKey.arrowDown,
      LogicalKeyboardKey.enter,
    ]) {
      await tester.sendKeyEvent(key);
      await tester.pumpAndSettle();
    }
    expect(done, ['two']);
    expect(find.text('Two'), findsNothing);
  });

  testWidgets('a right click and a long press open the context menu', (
    tester,
  ) async {
    await show(
      tester,
      ContextMenu(
        entries: [MenuEntry('Copy', onPressed: () {})],
        child: const SizedBox(width: 300, height: 200, child: Text('Area')),
      ),
    );
    await tester.tapAt(const Offset(120, 80), buttons: kSecondaryButton);
    await tester.pumpAndSettle();
    expect(find.text('Copy'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('Copy'), findsNothing);
    await tester.longPressAt(const Offset(120, 80));
    await tester.pumpAndSettle();
    expect(find.text('Copy'), findsOneWidget);
  });

  group('a popover', () {
    Future<void> open(WidgetTester tester, Alignment alignment) async {
      await show(
        tester,
        Align(
          alignment: alignment,
          child: Popover(
            builder: (_, toggle, focusNode) => ActionButton(
              label: 'More',
              focusNode: focusNode,
              onPressed: toggle,
            ),
            content: (_) =>
                InputField(label: 'Search', value: null, onChanged: (_) {}),
          ),
        ),
      );
      await tester.tap(find.text('More'));
      await tester.pumpAndSettle();
    }

    for (final alignment in [Alignment.topLeft, Alignment.bottomRight]) {
      testWidgets('stays on the screen: $alignment', (tester) async {
        await open(tester, alignment);
        final box = tester.getRect(find.byType(Surface));
        final button = tester.getRect(find.byType(ActionButton));
        expect(const Rect.fromLTWH(0, 0, 1000, 600).intersect(box), box);
        expect(box.overlaps(button), isFalse);
      });
    }

    testWidgets('closes with Escape and gives the keyboard back', (
      tester,
    ) async {
      await open(tester, Alignment.topLeft);
      await tester.tap(find.byType(TextField));
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.byType(TextField), findsNothing);
      final button = tester.widget<ActionButton>(find.byType(ActionButton));
      expect(button.focusNode!.hasFocus, isTrue);
    });

    testWidgets('closes with a click elsewhere', (tester) async {
      await open(tester, Alignment.topLeft);
      await tester.tapAt(const Offset(900, 500));
      await tester.pumpAndSettle();
      expect(find.byType(TextField), findsNothing);
    });
  });

  testWidgets('a message leaves alone, unless it offers an action', (
    tester,
  ) async {
    var undone = false;
    await opener(tester, (context) => showToast(context, 'Saved'));
    expect(find.text('Saved'), findsOneWidget);
    await tester.pump(const Duration(seconds: 6));
    await tester.pumpAndSettle();
    expect(find.text('Saved'), findsNothing);

    await opener(
      tester,
      (context) => showToast(
        context,
        'Removed',
        actionLabel: 'Undo',
        onAction: () => undone = true,
      ),
    );
    await tester.pump(const Duration(seconds: 60));
    await tester.tap(find.text('Undo'));
    await tester.pumpAndSettle();
    expect(undone, isTrue);
    expect(find.text('Removed'), findsNothing);
  });
}
