import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

Future<void> show(WidgetTester tester, Widget child, {double width = 1000}) {
  tester.view
    ..physicalSize = Size(width, 600)
    ..devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  return tester.pumpWidget(
    MaterialApp(
      theme: WorkspaceThemes.atlas.data(Brightness.light),
      home: Scaffold(body: child),
    ),
  );
}

void main() {
  testWidgets('a button acts, unless it is disabled', (tester) async {
    var taps = 0;
    await show(
      tester,
      Column(
        children: [
          ActionButton(label: 'On', onPressed: () => taps++),
          const ActionButton(label: 'Off', onPressed: null),
        ],
      ),
    );
    await tester.tap(find.text('On'));
    await tester.tap(find.text('Off'));
    expect(taps, 1);
  });

  testWidgets('a button with only an icon has a name', (tester) async {
    await show(
      tester,
      ActionButton(
        label: 'Close',
        icon: Icons.close,
        iconOnly: true,
        onPressed: () {},
      ),
    );
    expect(find.text('Close'), findsNothing);
    expect(find.bySemanticsLabel('Close'), findsOneWidget);
  });

  testWidgets('a variant of the application is used', (tester) async {
    final square = Variant.filled.adapt(
      (look, tokens) => look.copyWith(corners: BorderRadius.circular(1)),
    );
    await show(tester, Surface(variant: square, child: const Text('x')));
    final material = tester.widget<Material>(
      find.ancestor(of: find.text('x'), matching: find.byType(Material)).first,
    );
    expect(
      (material.shape! as RoundedRectangleBorder).borderRadius,
      BorderRadius.circular(1),
    );
  });

  testWidgets('a scrollable panel keeps its header', (tester) async {
    await show(
      tester,
      const SizedBox(
        height: 300,
        child: Panel(
          title: 'Title',
          scrollable: true,
          footer: Text('Footer'),
          child: SizedBox(height: 2000, child: Text('Body')),
        ),
      ),
    );
    await tester.dragFrom(const Offset(500, 150), const Offset(0, -200));
    await tester.pump();
    expect(tester.takeException(), isNull);
    expect(tester.getRect(find.text('Title')).top, greaterThanOrEqualTo(0));
    expect(tester.getRect(find.text('Footer')).bottom, lessThan(300));
  });

  testWidgets('columns wrap when there is not enough room', (tester) async {
    const columns = Columns(
      count: 3,
      minWidth: 200,
      children: [Text('a'), Text('b'), Text('c')],
    );
    double top(String text) => tester.getTopLeft(find.text(text)).dy;

    await show(tester, columns);
    expect(top('c'), top('a'));

    await show(tester, columns, width: 420);
    expect(top('b'), top('a'));
    expect(top('c'), greaterThan(top('a')));

    await show(tester, columns, width: 150);
    expect(top('b'), greaterThan(top('a')));
  });

  testWidgets('the side panel goes below on a narrow screen', (tester) async {
    const layout = SplitLayout(main: Text('main'), side: Text('side'));
    await show(tester, layout);
    expect(tester.getTopLeft(find.text('side')), const Offset(620, 0));

    await show(tester, layout, width: 400);
    expect(tester.getTopLeft(find.text('side')), const Offset(0, 330));
  });

  testWidgets('glass blurs what is behind', (tester) async {
    await show(tester, const Surface(variant: Variant.glass, child: Text('x')));
    expect(find.byType(BackdropFilter), findsOneWidget);
  });
}
