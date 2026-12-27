import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'palette.dart';
import 'theme.dart';
import 'widgets.dart';

/// Says what is wrong with a value, or null when it is right.
typedef Check<T> = String? Function(T? value);

/// The values and the errors of a form.
class FormController extends ChangeNotifier {
  FormController({
    Map<String, Object?> values = const {},
    this.requiredMessage = 'This field is required.',
  }) : _initial = Map.of(values),
       _values = Map.of(values);

  final String requiredMessage;

  Map<String, Object?> _initial;
  Map<String, Object?> _values;
  Map<String, String> _errors = {};
  final _fields = <String, _BoundState<dynamic>>{};

  /// What to send. A field that is no longer shown keeps its value.
  Map<String, Object?> get values => Map.unmodifiable(_values);

  /// By name of field, in the order of the page.
  Map<String, String> get errors => Map.unmodifiable(_errors);

  T? value<T>(String name) => _values[name] as T?;

  /// The label of a field, or its name when it is not shown.
  String labelOf(String name) => _fields[name]?.widget.label ?? name;

  /// Changes a value. An error on this field is checked again, not the others.
  void change(String name, Object? value) {
    _values[name] = value;
    if (_errors.containsKey(name)) {
      final error = _fields[name]?._check(value);
      if (error == null) {
        _errors.remove(name);
      } else {
        _errors[name] = error;
      }
    }
    notifyListeners();
  }

  /// Checks the fields on the page, and goes to the first error.
  bool validate() {
    _show({
      for (final MapEntry(key: name, value: field) in _fields.entries)
        name: ?field._check(_values[name]),
    });
    return _errors.isEmpty;
  }

  /// Shows the errors found by a server. Each one leaves when its field changes.
  void reject(Map<String, String> errors) => _show(Map.of(errors));

  void _show(Map<String, String> errors) {
    _errors = errors;
    notifyListeners();
    // The page moves once the errors have their place on it.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final first = errors.keys.map((name) => _fields[name]).nonNulls;
      if (first.isEmpty) return;
      unawaited(
        Scrollable.ensureVisible(
          first.first.context,
          alignment: 0.2,
          duration: const Duration(milliseconds: 200),
        ),
      );
    });
  }

  /// Goes back to the first values, or starts again from [values].
  void reset([Map<String, Object?>? values]) {
    if (values != null) _initial = Map.of(values);
    _values = Map.of(_initial);
    _errors = {};
    notifyListeners();
  }
}

/// Gives a [FormController] to the [Bound] fields below.
class FormArea extends InheritedNotifier<FormController> {
  const FormArea({
    super.key,
    required FormController controller,
    required super.child,
  }) : super(notifier: controller);

  static FormController of(BuildContext context) {
    final area = context.dependOnInheritedWidgetOfExactType<FormArea>();
    assert(area != null, 'Put a FormArea above.');
    return area!.notifier!;
  }
}

/// Links any field to the form above, under a name.
///
/// ```dart
/// Bound<String>(
///   name: 'email',
///   label: 'E-mail',
///   required: true,
///   check: (value) => value!.contains('@') ? null : 'Not an e-mail address.',
///   builder: (field) => InputField(
///     label: field.label,
///     value: field.value,
///     error: field.error,
///     required: field.required,
///     onChanged: field.change,
///   ),
/// )
/// ```
class Bound<T> extends StatefulWidget {
  const Bound({
    super.key,
    required this.name,
    required this.label,
    required this.builder,
    this.required = false,
    this.check,
  });

  final String name, label;

  /// Refuses an empty text, an empty list, and a box that is not checked.
  final bool required;

  /// Only called on a value that is not empty.
  final Check<T>? check;

  final Widget Function(BoundField<T> field) builder;

  @override
  State<Bound<T>> createState() => _BoundState<T>();
}

/// What a [Bound] gives to its field.
class BoundField<T> {
  const BoundField({
    required this.label,
    required this.value,
    required this.error,
    required this.required,
    required this.change,
  });

  final String label;
  final T? value;
  final String? error;
  final bool required;
  final ValueChanged<T?> change;
}

class _BoundState<T> extends State<Bound<T>> {
  FormController? _form;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final form = FormArea.of(context);
    if (form != _form) {
      _leave(widget.name);
      _form = form;
      _enter();
    }
  }

  @override
  void didUpdateWidget(Bound<T> old) {
    super.didUpdateWidget(old);
    if (old.name != widget.name) {
      _leave(old.name);
      _enter();
    }
  }

  @override
  void dispose() {
    _leave(widget.name);
    super.dispose();
  }

  void _enter() => _form!._fields[widget.name] = this;

  void _leave(String name) {
    if (_form?._fields[name] == this) _form!._fields.remove(name);
  }

  String? _check(Object? value) {
    final empty = switch (value) {
      null || false => true,
      final String text => text.trim().isEmpty,
      final Iterable<Object?> list => list.isEmpty,
      _ => false,
    };
    if (empty) return widget.required ? _form!.requiredMessage : null;
    return widget.check?.call(value as T);
  }

  @override
  Widget build(BuildContext context) {
    final form = FormArea.of(context);
    return widget.builder(
      BoundField(
        label: widget.label,
        value: form.value<T>(widget.name),
        error: form._errors[widget.name],
        required: widget.required,
        change: (value) => form.change(widget.name, value),
      ),
    );
  }
}

/// The list of the errors of the form above, read aloud when it appears.
class FormSummary extends StatelessWidget {
  const FormSummary({super.key, this.title = _title});

  final String Function(int count) title;

  static String _title(int count) =>
      count == 1 ? '1 field to correct' : '$count fields to correct';

  @override
  Widget build(BuildContext context) {
    final form = FormArea.of(context);
    final errors = form._errors;
    if (errors.isEmpty) return const SizedBox.shrink();
    return Semantics(
      liveRegion: true,
      child: Padding(
        padding: EdgeInsets.only(bottom: ThemeTokens.of(context).spacing * 2),
        child: Notice(
          tone: Tone.danger,
          icon: Icons.error_outline,
          title: title(errors.length),
          message: [
            for (final MapEntry(key: name, value: error) in errors.entries)
              '${form.labelOf(name)}: $error',
          ].join('\n'),
        ),
      ),
    );
  }
}
