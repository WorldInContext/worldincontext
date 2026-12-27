import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

/// Shows [child] alone on a page of [width] by 600.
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
