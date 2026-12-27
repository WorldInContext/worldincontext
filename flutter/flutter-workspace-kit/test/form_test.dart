import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'show.dart';

void main() {
  Widget text(String name, {bool required = false, Check<String>? check}) =>
      Bound<String>(
        name: name,
        label: name.toUpperCase(),
        required: required,
        check: check,
        builder: (field) => InputField(
          label: field.label,
          value: field.value,
          error: field.error,
          required: field.required,
          onChanged: field.change,
        ),
      );

  Future<void> page(
    WidgetTester tester,
    FormController form,
    List<Widget> fields,
  ) => show(
    tester,
    FormArea(
      controller: form,
      child: SingleChildScrollView(
        child: Column(children: [const FormSummary(), ...fields]),
      ),
    ),
  );

  testWidgets('errors are shown on request and leave when corrected', (
    tester,
  ) async {
    final form = FormController();
    addTearDown(form.dispose);
    await page(tester, form, [
      text('name', required: true),
      text('mail', check: (v) => v!.contains('@') ? null : 'No @.'),
    ]);
    form.change('mail', 'ada');
    await tester.pump();
    expect(form.errors, isEmpty);

    expect(form.validate(), isFalse);
    await tester.pumpAndSettle();
    expect(form.errors, {'name': 'This field is required.', 'mail': 'No @.'});
    expect(find.text('2 fields to correct'), findsOneWidget);
    expect(find.text('No @.'), findsOneWidget);

    form.change('mail', 'ada@example.org');
    await tester.pump();
    expect(form.errors.keys, ['name']);
    form.change('name', 'Ada');
    expect(form.validate(), isTrue);
    expect(form.values, {'name': 'Ada', 'mail': 'ada@example.org'});
  });

  testWidgets('an error of the server leaves when its field changes', (
    tester,
  ) async {
    final form = FormController(values: {'name': 'Ada'});
    addTearDown(form.dispose);
    await page(tester, form, [text('name')]);
    form.reject({'name': 'Taken.', 'other': 'Unknown field.'});
    await tester.pumpAndSettle();
    expect(find.text('Taken.'), findsOneWidget);
    expect(find.textContaining('other: Unknown field.'), findsOneWidget);
    await tester.enterText(find.byType(EditableText), 'Grace');
    await tester.pump();
    expect(form.errors.keys, ['other']);
  });

  testWidgets('a field that is not shown is not checked', (tester) async {
    final form = FormController();
    addTearDown(form.dispose);
    await page(tester, form, [text('name', required: true)]);
    expect(form.validate(), isFalse);
    await tester.pumpAndSettle();
    await page(tester, form, []);
    expect(form.validate(), isTrue);
  });

  testWidgets('the page goes to the first error', (tester) async {
    final form = FormController(values: {'top': 'x'});
    addTearDown(form.dispose);
    await page(tester, form, [
      text('top', required: true),
      const SizedBox(height: 2000),
      text('low', required: true),
    ]);
    form.validate();
    await tester.pumpAndSettle();
    expect(tester.getCenter(find.text('LOW *')).dy, inInclusiveRange(0, 600));
  });

  testWidgets('a reset gives the first values back', (tester) async {
    final form = FormController(values: {'name': 'Ada'});
    addTearDown(form.dispose);
    await page(tester, form, [text('name')]);
    await tester.enterText(find.byType(EditableText), 'Grace');
    form.reset();
    await tester.pump();
    expect(form.values, {'name': 'Ada'});
    expect(find.text('Ada'), findsOneWidget);
  });
}
