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
        children: [
          Keeper<T>(initial: initial, builder: builder),
          const Spacer(),
          const TextField(key: Key('other')),
        ],
      ),
    );
    return tester.state(find.byType(Keeper<T>));
  }

  Future<void> leave(WidgetTester tester) async {
    await tester.tap(find.byKey(const Key('other')));
    await tester.pumpAndSettle();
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

  group('a number', () {
    Future<KeeperState<num>> number(
      WidgetTester tester, {
      num? initial,
      num step = 1,
      int decimals = 0,
    }) => keep<num>(
      tester,
      initial: initial,
      (value, change) => NumberField(
        label: 'Number',
        value: value,
        step: step,
        decimals: decimals,
        max: 10,
        onChanged: change,
      ),
    );

    testWidgets('accepts a comma and is tidied at the end', (tester) async {
      final field = await number(tester, decimals: 2);
      await tester.tap(find.byType(EditableText).first);
      for (final (typed, value) in [
        ('1', 1),
        ('1,', 1.0),
        ('1,5', 1.5),
        ('1,50', 1.5),
      ]) {
        await tester.enterText(find.byType(EditableText).first, typed);
        await tester.pump();
        expect(field.value, value);
        expect(shown(tester), typed);
      }
      await leave(tester);
      expect(shown(tester), '1.5');
    });

    testWidgets('refuses letters and too many decimals', (tester) async {
      final field = await number(tester, initial: 7, decimals: 1);
      await tester.enterText(find.byType(EditableText).first, 'abc');
      await tester.enterText(find.byType(EditableText).first, '1.234');
      expect(field.value, 7);
    });

    testWidgets('has exact steps that stop at the limit', (tester) async {
      final field = await number(tester, initial: 0.1, step: 0.2, decimals: 1);
      await tester.tap(find.byTooltip('More'));
      await tester.pump();
      expect(field.value, 0.3);
      expect(shown(tester), '0.3');
      field.change(9.9);
      await tester.pump();
      await tester.tap(find.byTooltip('More'));
      await tester.pump();
      expect(field.value, 10);
      expect(shown(tester), '10');
      await tester.tap(find.byTooltip('More'));
      expect(field.value, 10);
    });

    testWidgets('keeps every digit of a large integer', (tester) async {
      await number(tester, initial: 9007199254740991);
      expect(shown(tester), '9007199254740991');
    });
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

  testWidgets('several answers keep the order of the list', (tester) async {
    final field = await keep<List<String>>(
      tester,
      (value, change) => MultiSelectField(
        label: 'Countries',
        value: value,
        options: options,
        onChanged: change,
      ),
    );
    await tester.tap(find.text('Countries'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('États-Unis'));
    await tester.pump();
    await tester.tap(find.text('France'));
    await tester.pump();
    expect(field.value, ['fr', 'us']);
  });

  group('a search', () {
    Future<KeeperState<Option<String>>> search(
      WidgetTester tester, {
      Option<String>? initial,
      Option<String> Function(String text)? create,
      Future<List<Option<String>>> Function(String text)? remote,
    }) => keep<Option<String>>(
      tester,
      initial: initial,
      (value, change) => SearchField(
        label: 'Country',
        value: value,
        options: options,
        create: create,
        search: remote,
        onChanged: change,
      ),
    );
    final input = find.byType(EditableText).first;

    testWidgets('ignores accents and is chosen with the keyboard', (
      tester,
    ) async {
      final field = await search(tester);
      await tester.enterText(input, 'etats');
      await tester.pumpAndSettle();
      expect(find.text('États-Unis'), findsOneWidget);
      expect(find.text('France'), findsNothing);
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(field.value, const Option('us', 'États-Unis'));
      expect(shown(tester), 'États-Unis');
    });

    testWidgets('forgets a text that is not an answer', (tester) async {
      final field = await search(tester, initial: options.first);
      await tester.enterText(input, 'Fran');
      await leave(tester);
      expect(field.value, options.first);
      expect(shown(tester), 'France');
    });

    testWidgets('can create an answer', (tester) async {
      final field = await search(tester, create: (text) => Option('new', text));
      await tester.enterText(input, 'Atlantis');
      await leave(tester);
      expect(field.value?.label, 'Atlantis');
      expect(shown(tester), 'Atlantis');
    });

    testWidgets('empties the value with its text', (tester) async {
      final field = await search(tester, initial: options.first);
      await tester.enterText(input, '');
      await tester.pumpAndSettle();
      expect(field.value, isNull);
    });

    testWidgets('asks the server only after a pause', (tester) async {
      final asked = <String>[];
      final field = await search(
        tester,
        remote: (text) async {
          asked.add(text);
          return [const Option('at', 'Atlantis')];
        },
      );
      for (final text in ['a', 'at', 'atl']) {
        await tester.enterText(input, text);
        await tester.pump(const Duration(milliseconds: 50));
      }
      await tester.pump(const Duration(milliseconds: 300));
      await tester.pumpAndSettle();
      expect(asked, ['atl']);
      await tester.tap(find.text('Atlantis'));
      await tester.pumpAndSettle();
      expect(field.value?.value, 'at');
    });
  });

  for (final buttons in [false, true]) {
    testWidgets('one visible answer, buttons: $buttons', (tester) async {
      final field = await keep<String>(
        tester,
        (value, change) => ChoiceField(
          label: 'Country',
          value: value,
          options: options,
          buttons: buttons,
          onChanged: change,
        ),
      );
      await tester.tap(find.text('France'));
      await tester.pump();
      expect(field.value, 'fr');
    });
  }

  testWidgets('a box can stay undecided', (tester) async {
    final field = await keep<bool>(
      tester,
      (value, change) => CheckField(
        label: 'Verified',
        value: value,
        undecided: true,
        onChanged: change,
      ),
    );
    final seen = <bool?>[field.value];
    for (var i = 0; i < 3; i++) {
      await tester.tap(find.text('Verified'));
      await tester.pump();
      seen.add(field.value);
    }
    expect(seen, [null, false, true, null]);
  });

  testWidgets('a day is chosen in a calendar that starts on it', (
    tester,
  ) async {
    final field = await keep<DateTime>(
      tester,
      initial: DateTime(1980, 5, 10),
      (value, change) => DateField(
        label: 'Day',
        value: value,
        first: DateTime(1900),
        last: DateTime(1999, 12, 31),
        onChanged: change,
      ),
    );
    await tester.tap(find.text('Day'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('15'));
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    expect(field.value, DateTime(1980, 5, 15));
  });

  testWidgets('a day outside the limits still opens the calendar', (
    tester,
  ) async {
    await keep<DateTime>(
      tester,
      (value, change) => DateField(
        label: 'Day',
        value: value,
        first: DateTime(1900),
        last: DateTime(1999, 12, 31),
        isAllowed: (day) => day.day == 1,
        onChanged: change,
      ),
    );
    await tester.tap(find.text('Day'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('December 1999'), findsOneWidget);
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
