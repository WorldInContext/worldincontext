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
