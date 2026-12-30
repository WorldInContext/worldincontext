import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'show.dart';

/// Keeps the value of a field, as an application does.
class Keeper<T> extends StatefulWidget {
  const Keeper({super.key, this.initial, required this.builder});

  final T? initial;
  final Widget Function(T? value, ValueChanged<T?> change) builder;

  @override
  State<Keeper<T>> createState() => KeeperState<T>();
}

class KeeperState<T> extends State<Keeper<T>> {
  late T? value = widget.initial;

  void change(T? next) => setState(() => value = next);

  @override
  Widget build(BuildContext context) => widget.builder(value, change);
}

void main() {
  /// Shows a field and gives a way to read and change its value.
  Future<KeeperState<T>> keep<T>(
    WidgetTester tester,
    Widget Function(T? value, ValueChanged<T?> change) builder, {
    T? initial,
  }) async {
    await show(
      tester,
      Column(
        children: [Keeper<T>(initial: initial, builder: builder)],
      ),
    );
    return tester.state(find.byType(Keeper<T>));
  }

  String shown(WidgetTester tester) => tester
      .widget<EditableText>(find.byType(EditableText).first)
      .controller
      .text;

  testWidgets('a text is null when it is empty', (tester) async {
    final field = await keep<String>(
      tester,
      (value, change) =>
          InputField(label: 'Name', value: value, onChanged: change),
    );
    await tester.enterText(find.byType(EditableText).first, 'Ada');
    expect(field.value, 'Ada');
    await tester.enterText(find.byType(EditableText).first, '');
    expect(field.value, isNull);

    field.change('From the application');
    await tester.pump();
    expect(shown(tester), 'From the application');
  });

  testWidgets('a password is hidden until asked', (tester) async {
    await keep<String>(
      tester,
      (value, change) => InputField(
        label: 'Password',
        value: value,
        secret: true,
        onChanged: change,
      ),
    );
    bool hidden() => tester
        .widget<EditableText>(find.byType(EditableText).first)
        .obscureText;
    expect(hidden(), isTrue);
    await tester.tap(find.byTooltip('Show'));
    await tester.pump();
    expect(hidden(), isFalse);
  });

  const options = [
    Option('fr', 'France'),
    Option('ci', "Côte d'Ivoire"),
    Option('us', 'États-Unis'),
  ];

  testWidgets('an answer is chosen in a menu, then removed', (tester) async {
    final field = await keep<String>(
      tester,
      (value, change) => SelectField(
        label: 'Country',
        value: value,
        options: options,
        onChanged: change,
      ),
    );
    await tester.tap(find.text('Country'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('France'));
    await tester.pumpAndSettle();
    expect(field.value, 'fr');
    expect(find.text('France'), findsOneWidget);
    await tester.tap(find.byTooltip('Delete'));
    await tester.pump();
    expect(field.value, isNull);
  });

  testWidgets('a disabled field does not open and keeps its value', (
    tester,
  ) async {
    await show(
      tester,
      const SelectField(
        label: 'Country',
        value: 'fr',
        options: options,
        onChanged: null,
      ),
    );
    await tester.tap(find.text('France'));
    await tester.pumpAndSettle();
    expect(find.text('États-Unis'), findsNothing);
    expect(find.byTooltip('Delete'), findsNothing);
  });

  testWidgets('a menu opens with the keyboard', (tester) async {
    final field = await keep<String>(
      tester,
      (value, change) => SelectField(
        label: 'Country',
        value: value,
        options: options,
        onChanged: change,
      ),
    );
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(field.value, 'ci');
  });
}
