import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'colors.dart';
import 'overlays.dart' show focusMenuLine;
import 'palette.dart';
import 'theme.dart';
import 'variant.dart';
import 'widgets.dart';

/// An input with a label, a help text and an error.
///
/// It shows [value] and tells the changes to [onChanged]: the application, or a form, keeps the
/// value. Extend it and use [decoration] to add an input that looks like the others.
abstract class Field<T> extends StatelessWidget {
  const Field({
    super.key,
    required this.label,
    required this.value,
    required this.onChanged,
    this.help,
    this.error,
    this.required = false,
    this.variant = Variant.field,
    this.tone = Tone.neutral,
  });

  final String label;

  /// Null when empty.
  final T? value;

  /// Null disables the input.
  final ValueChanged<T?>? onChanged;

  /// Replaced by [error] when there is one.
  final String? help;

  final String? error;

  /// Adds a star to the label. The check is made by the form.
  final bool required;

  final Variant variant;
  final Tone tone;

  bool get enabled => onChanged != null;

  String get fullLabel => required ? '$label *' : label;

  /// The box around the input. Without [boxed], only the label, the help and the error.
  InputDecoration decoration(
    BuildContext context, {
    String? hint,
    Widget? prefix,
    Widget? suffix,
    bool boxed = true,
    bool labelled = true,
  }) {
    final tokens = ThemeTokens.of(context);
    final colors = tokens.palette;
    final look = variant.resolve(tokens, tone);
    final danger = colors.readable(colors.danger);
    final fill = !boxed
        ? Colors.transparent
        : enabled
        ? look.background
        : colors.subtle;
    // A transparent fill shows the surface below.
    final behind = [if (fill.a > 0.5) fill else colors.surface];
    final muted = readableOn(behind, colors.mutedText);
    InputBorder line(BorderSide side) => boxed
        ? _BoxBorder(borderRadius: look.corners, borderSide: side)
        : InputBorder.none;
    final thick = math.max<double>(2, tokens.borderWidth + 1);
    final focused = line(
      BorderSide(color: colors.readable(colors.primary), width: thick),
    );
    return InputDecoration(
      labelText: labelled ? fullLabel : null,
      helperText: help,
      errorText: error,
      hintText: hint,
      prefixIcon: prefix,
      suffixIcon: suffix,
      helperMaxLines: 4,
      errorMaxLines: 4,
      enabled: enabled,
      filled: boxed,
      fillColor: fill,
      hoverColor: Colors.transparent,
      floatingLabelBehavior: FloatingLabelBehavior.always,
      labelStyle: TextStyle(color: muted),
      floatingLabelStyle: TextStyle(color: muted, fontWeight: FontWeight.w600),
      hintStyle: TextStyle(color: muted),
      helperStyle: TextStyle(color: colors.mutedText),
      errorStyle: TextStyle(color: danger),
      prefixIconColor: muted,
      suffixIconColor: muted,
      contentPadding: boxed
          ? const EdgeInsets.symmetric(horizontal: 12, vertical: 8)
          : EdgeInsets.zero,
      enabledBorder: line(look.side),
      disabledBorder: line(tokens.side(colors.border)),
      focusedBorder: focused,
      errorBorder: line(
        BorderSide(color: danger, width: math.max(1, tokens.borderWidth)),
      ),
      focusedErrorBorder: line(BorderSide(color: danger, width: thick)),
    );
  }

  /// The colour of the value.
  Color ink(BuildContext context) {
    final tokens = ThemeTokens.of(context);
    return enabled
        ? readableOn([
            if (variant.resolve(tokens, tone).background case final fill
                when fill.a > 0.5)
              fill
            else
              tokens.palette.surface,
          ], tokens.palette.text)
        : tokens.palette.mutedText;
  }

  /// The button that empties the input, when it is allowed and useful.
  Widget? clearButton(BuildContext context) =>
      enabled && !required && value != null
      ? IconButton(
          icon: const Icon(Icons.close, size: 18),
          tooltip: MaterialLocalizations.of(context).deleteButtonTooltip,
          onPressed: () => onChanged!(null),
        )
      : null;
}

/// An outline that keeps the label inside the box, so that it is readable on any fill.
class _BoxBorder extends OutlineInputBorder {
  const _BoxBorder({super.borderSide, super.borderRadius});

  @override
  bool get isOutline => false;

  @override
  _BoxBorder copyWith({
    BorderSide? borderSide,
    BorderRadius? borderRadius,
    double? gapPadding,
  }) => _BoxBorder(
    borderSide: borderSide ?? this.borderSide,
    borderRadius: borderRadius ?? this.borderRadius,
  );

  @override
  _BoxBorder scale(double t) =>
      _BoxBorder(borderSide: borderSide.scale(t), borderRadius: borderRadius);

  @override
  ShapeBorder? lerpFrom(ShapeBorder? a, double t) =>
      a is _BoxBorder ? _between(a, this, t) : super.lerpFrom(a, t);

  @override
  ShapeBorder? lerpTo(ShapeBorder? b, double t) =>
      b is _BoxBorder ? _between(this, b, t) : super.lerpTo(b, t);

  static _BoxBorder _between(_BoxBorder a, _BoxBorder b, double t) =>
      _BoxBorder(
        borderSide: BorderSide.lerp(a.borderSide, b.borderSide, t),
        borderRadius: BorderRadius.lerp(a.borderRadius, b.borderRadius, t)!,
      );

  @override
  void paint(
    Canvas canvas,
    Rect rect, {
    double? gapStart,
    double gapExtent = 0,
    double gapPercentage = 0,
    TextDirection? textDirection,
  }) => super.paint(canvas, rect, textDirection: textDirection);
}

/// Text: a line, a paragraph or a password.
class InputField extends Field<String> {
  const InputField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
    this.hint,
    this.prefix,
    this.suffix,
    this.lines = 1,
    this.secret = false,
    this.revealLabel = 'Show',
    this.maxLength,
    this.keyboardType,
    this.autofillHints,
    this.formatters = const [],
    this.autofocus = false,
    this.focusNode,
    this.onSubmitted,
  }) : assert(lines == 1 || !secret);

  final String? hint;

  /// At the start and at the end of the box, such as an icon or an [ActionButton].
  final Widget? prefix, suffix;

  /// Height of a paragraph. It then grows with the text.
  final int lines;

  /// Hides the text, with a button named [revealLabel] to show it.
  final bool secret;

  final String revealLabel;
  final int? maxLength;
  final TextInputType? keyboardType;
  final Iterable<String>? autofillHints;
  final List<TextInputFormatter> formatters;
  final bool autofocus;
  final FocusNode? focusNode;
  final ValueChanged<String>? onSubmitted;

  @override
  Widget build(BuildContext context) => _TextBox(
    text: value ?? '',
    isCurrent: (text) => text == (value ?? ''),
    onChanged: onChanged,
    lines: lines,
    secret: secret,
    maxLength: maxLength,
    keyboardType: keyboardType,
    autofillHints: autofillHints,
    formatters: formatters,
    autofocus: autofocus,
    focusNode: focusNode,
    onSubmitted: onSubmitted,
    style: TextStyle(color: ink(context)),
    decoration: (hidden, toggle) => decoration(
      context,
      hint: hint,
      prefix: prefix,
      suffix: secret
          ? IconButton(
              icon: Icon(hidden ? Icons.visibility : Icons.visibility_off),
              isSelected: !hidden,
              tooltip: revealLabel,
              onPressed: toggle,
            )
          : suffix,
    ),
  );
}

/// A number, with buttons to go up and down.
///
/// Both `.` and `,` are accepted before the decimals. A typed number out of [min] and [max] is
/// kept, for the form to refuse it with a clear message: changing it silently would be worse.
class NumberField extends Field<num> {
  const NumberField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
    this.min,
    this.max,
    this.step = 1,
    this.decimals = 0,
    this.unit,
    this.separator = '.',
    this.lessLabel = 'Less',
    this.moreLabel = 'More',
  });

  /// Limits of the buttons.
  final num? min, max;

  /// What a button adds or removes.
  final num step;

  /// The most digits after the separator.
  final int decimals;

  /// Such as `km` or `%`.
  final String? unit;

  /// Shown before the decimals.
  final String separator;

  final String lessLabel, moreLabel;

  static num? _parse(String text) => num.tryParse(text.replaceAll(',', '.'));

  String get _text {
    final value = this.value;
    if (value == null) return '';
    if (value is int) return '$value';
    var text = value.toStringAsFixed(decimals);
    if (text.contains('.')) {
      text = text.replaceFirst(RegExp(r'\.?0+$'), '');
    }
    return text.replaceFirst('.', separator);
  }

  void _add(num amount) {
    var next = (value ?? 0) + amount;
    if (min case final min? when next < min) next = min;
    if (max case final max? when next > max) next = max;
    // 0.1 + 0.2 must give 0.3.
    onChanged!(next is int ? next : num.parse(next.toStringAsFixed(decimals)));
  }

  @override
  Widget build(BuildContext context) {
    Widget button(String name, IconData icon, num amount, bool possible) =>
        IconButton(
          icon: Icon(icon, size: 18),
          tooltip: name,
          onPressed: enabled && possible ? () => _add(amount) : null,
        );
    final value = this.value;
    return _TextBox(
      text: _text,
      isCurrent: (text) => _parse(text) == value,
      onChanged: onChanged == null ? null : (text) => onChanged!(_parse(text!)),
      tidy: true,
      keyboardType: TextInputType.numberWithOptions(
        decimal: decimals > 0,
        signed: min == null || min! < 0,
      ),
      formatters: [
        TextInputFormatter.withFunction(
          (before, after) =>
              RegExp(
                decimals == 0 ? r'^-?\d*$' : '^-?\\d*([.,]\\d{0,$decimals})?\$',
              ).hasMatch(after.text)
              ? after
              : before,
        ),
      ],
      style: TextStyle(color: ink(context)),
      decoration: (_, _) => decoration(
        context,
        suffix: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (unit case final unit?) Text(unit),
            button(
              lessLabel,
              Icons.remove,
              -step,
              value == null || min == null || value > min!,
            ),
            button(
              moreLabel,
              Icons.add,
              step,
              value == null || max == null || value < max!,
            ),
          ],
        ),
      ),
    );
  }
}

/// A text box that shows the text of its parent, but does not disturb the user who types.
class _TextBox extends StatefulWidget {
  const _TextBox({
    required this.text,
    required this.isCurrent,
    required this.onChanged,
    required this.decoration,
    required this.style,
    this.lines = 1,
    this.secret = false,
    this.tidy = false,
    this.maxLength,
    this.keyboardType,
    this.autofillHints,
    this.formatters = const [],
    this.autofocus = false,
    this.focusNode,
    this.onSubmitted,
  });

  final String text;

  /// Whether what is typed already means the value, even written another way.
  final bool Function(String text) isCurrent;

  final ValueChanged<String?>? onChanged;
  final InputDecoration Function(bool hidden, VoidCallback toggle) decoration;
  final TextStyle style;
  final int lines;
  final bool secret;

  /// Writes [text] back when the user leaves.
  final bool tidy;

  final int? maxLength;
  final TextInputType? keyboardType;
  final Iterable<String>? autofillHints;
  final List<TextInputFormatter> formatters;
  final bool autofocus;
  final FocusNode? focusNode;
  final ValueChanged<String>? onSubmitted;

  @override
  State<_TextBox> createState() => _TextBoxState();
}

class _TextBoxState extends State<_TextBox> {
  late final _text = TextEditingController(text: widget.text);
  bool _hidden = true;

  @override
  void didUpdateWidget(_TextBox old) {
    super.didUpdateWidget(old);
    if (!widget.isCurrent(_text.text)) _write();
  }

  void _write() => _text.value = TextEditingValue(
    text: widget.text,
    selection: TextSelection.collapsed(offset: widget.text.length),
  );

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Focus(
    canRequestFocus: false,
    skipTraversal: true,
    onFocusChange: (focused) {
      if (!focused && widget.tidy && _text.text != widget.text) _write();
    },
    child: TextField(
      controller: _text,
      enabled: widget.onChanged != null,
      autofocus: widget.autofocus,
      focusNode: widget.focusNode,
      onChanged: (text) => widget.onChanged!(text.isEmpty ? null : text),
      onSubmitted: widget.onSubmitted,
      obscureText: widget.secret && _hidden,
      enableSuggestions: !widget.secret,
      autocorrect: !widget.secret,
      minLines: widget.lines,
      maxLines: widget.lines == 1 ? 1 : null,
      maxLength: widget.maxLength,
      keyboardType: widget.keyboardType,
      autofillHints: widget.autofillHints,
      inputFormatters: widget.formatters,
      style: widget.style,
      decoration: widget.decoration(
        _hidden,
        () => setState(() => _hidden = !_hidden),
      ),
    ),
  );
}

/// One of the answers of a [SelectField], [MultiSelectField], [ChoiceField] or [SearchField].
///
/// Two options with the same [value] are equal.
@immutable
class Option<T> {
  const Option(
    this.value,
    this.label, {
    this.detail,
    this.icon,
    this.enabled = true,
  });

  final T value;
  final String label;
  final String? detail;
  final IconData? icon;
  final bool enabled;

  @override
  bool operator ==(Object other) => other is Option<T> && other.value == value;

  @override
  int get hashCode => value.hashCode;
}

/// A box that acts as a button and shows a value.
class _PressBox extends StatefulWidget {
  const _PressBox({
    required this.decoration,
    required this.color,
    required this.onTap,
    required this.child,
    this.focusNode,
  });

  final InputDecoration decoration;
  final Color color;
  final VoidCallback? onTap;
  final Widget child;
  final FocusNode? focusNode;

  @override
  State<_PressBox> createState() => _PressBoxState();
}

class _PressBoxState extends State<_PressBox> {
  bool _focused = false;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    enabled: widget.onTap != null,
    child: InkWell(
      focusNode: widget.focusNode,
      onTap: widget.onTap,
      onFocusChange: (focused) => setState(() => _focused = focused),
      focusColor: Colors.transparent,
      hoverColor: Colors.transparent,
      borderRadius: ThemeTokens.of(context).corners,
      child: InputDecorator(
        decoration: widget.decoration,
        isFocused: _focused,
        child: DefaultTextStyle.merge(
          style: TextStyle(color: widget.color, fontSize: 16),
          child: widget.child,
        ),
      ),
    ),
  );
}

/// A [_PressBox] that opens a menu of its own width.
class _MenuBox extends StatefulWidget {
  const _MenuBox({
    required this.decoration,
    required this.color,
    required this.enabled,
    required this.items,
    required this.child,
  });

  final InputDecoration decoration;
  final Color color;
  final bool enabled;

  /// Builds the lines. The keyboard starts on the one that gets the node.
  final List<Widget> Function(FocusNode start) items;

  final Widget child;

  @override
  State<_MenuBox> createState() => _MenuBoxState();
}

class _MenuBoxState extends State<_MenuBox> {
  final _focus = FocusNode();
  final _start = FocusNode();

  @override
  void dispose() {
    _focus.dispose();
    _start.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) => MenuAnchor(
      childFocusNode: _focus,
      onOpen: () => focusMenuLine(_start),
      style: MenuStyle(
        minimumSize: WidgetStatePropertyAll(Size(constraints.maxWidth, 0)),
        maximumSize: WidgetStatePropertyAll(Size(constraints.maxWidth, 320)),
      ),
      menuChildren: widget.items(_start),
      builder: (context, menu, _) => _PressBox(
        focusNode: _focus,
        decoration: widget.decoration,
        color: widget.color,
        onTap: widget.enabled
            ? () => menu.isOpen ? menu.close() : menu.open()
            : null,
        child: widget.child,
      ),
    ),
  );
}

class _OptionText<T> extends StatelessWidget {
  const _OptionText(this.option);

  final Option<T> option;

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(option.label),
      if (option.detail case final detail?)
        Text(
          detail,
          style: TextStyle(
            fontSize: 12,
            color: ThemeTokens.of(context).palette.mutedText,
          ),
        ),
    ],
  );
}

/// One answer in a menu. For a long list, prefer [SearchField].
class SelectField<T> extends Field<T> {
  const SelectField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    required this.options,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
    this.hint,
  });

  final List<Option<T>> options;
  final String? hint;

  @override
  Widget build(BuildContext context) {
    final colors = ThemeTokens.of(context).palette;
    final selected = options.where((option) => option.value == value);
    final first =
        selected.firstOrNull ??
        options.where((option) => option.enabled).firstOrNull;
    return _MenuBox(
      enabled: enabled && options.isNotEmpty,
      color: ink(context),
      decoration: decoration(
        context,
        suffix: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            ?clearButton(context),
            const Padding(
              padding: EdgeInsets.all(12),
              child: Icon(Icons.expand_more),
            ),
          ],
        ),
      ),
      items: (start) => [
        for (final option in options)
          Semantics(
            selected: option.value == value,
            child: MenuItemButton(
              focusNode: option == first ? start : null,
              onPressed: option.enabled ? () => onChanged!(option.value) : null,
              leadingIcon: option.icon == null ? null : Icon(option.icon),
              trailingIcon: option.value == value
                  ? Icon(Icons.check, color: colors.readable(colors.primary))
                  : null,
              style: MenuItemButton.styleFrom(minimumSize: const Size(0, 48)),
              child: _OptionText(option),
            ),
          ),
      ],
      child: Text(
        selected.firstOrNull?.label ?? hint ?? '',
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
      ),
    );
  }
}

/// Several answers in a menu, shown as tags.
class MultiSelectField<T> extends Field<List<T>> {
  const MultiSelectField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    required this.options,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
    this.hint,
  });

  final List<Option<T>> options;
  final String? hint;

  @override
  Widget build(BuildContext context) {
    final values = value ?? const [];
    final selected = options.where((option) => values.contains(option.value));
    return _MenuBox(
      enabled: enabled && options.isNotEmpty,
      color: ink(context),
      decoration: decoration(
        context,
        suffix: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            ?clearButton(context),
            const Padding(
              padding: EdgeInsets.all(12),
              child: Icon(Icons.expand_more),
            ),
          ],
        ),
      ),
      items: (start) => [
        for (final option in options)
          CheckboxMenuButton(
            closeOnActivate: false,
            focusNode: option == options.first ? start : null,
            value: values.contains(option.value),
            style: MenuItemButton.styleFrom(minimumSize: const Size(0, 48)),
            onChanged: !option.enabled
                ? null
                : (checked) {
                    // In the order of the options, whatever the order of the clicks.
                    final next = [
                      for (final other in options)
                        if (other == option
                            ? checked!
                            : values.contains(other.value))
                          other.value,
                    ];
                    onChanged!(next.isEmpty ? null : next);
                  },
            child: _OptionText(option),
          ),
      ],
      child: selected.isEmpty
          ? Text(hint ?? '')
          : Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Wrap(
                spacing: 4,
                runSpacing: 4,
                children: [
                  for (final option in selected)
                    Tag(option.label, tone: Tone.primary),
                ],
              ),
            ),
    );
  }
}

/// One answer found by typing, in [options] or from a server with [search].
///
/// The value is the option and not only its value, since its label may not be in a list yet.
class SearchField<T extends Object> extends Field<Option<T>> {
  const SearchField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    this.options = const [],
    this.search,
    this.create,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
    this.hint,
  });

  /// Case and accents are ignored: `etats` finds `États-Unis`.
  final List<Option<T>> options;

  /// Replaces [options]. It is called when the user pauses, and must not throw.
  final Future<List<Option<T>>> Function(String text)? search;

  /// Accepts a text that is not in the list. Without it, such a text is forgotten.
  final Option<T> Function(String text)? create;

  final String? hint;

  @override
  Widget build(BuildContext context) => _SearchBox(
    field: this,
    style: TextStyle(color: ink(context)),
    decoration: decoration(
      context,
      hint: hint,
      prefix: const Icon(Icons.search),
      suffix: clearButton(context),
    ),
  );
}

class _SearchBox<T extends Object> extends StatefulWidget {
  const _SearchBox({
    required this.field,
    required this.style,
    required this.decoration,
  });

  final SearchField<T> field;
  final TextStyle style;
  final InputDecoration decoration;

  @override
  State<_SearchBox<T>> createState() => _SearchBoxState<T>();
}

class _SearchBoxState<T extends Object> extends State<_SearchBox<T>> {
  late final _text = TextEditingController(text: _label);
  final _focus = FocusNode();

  String get _label => widget.field.value?.label ?? '';

  @override
  void initState() {
    super.initState();
    _focus.addListener(_leave);
  }

  @override
  void didUpdateWidget(_SearchBox<T> old) {
    super.didUpdateWidget(old);
    if (widget.field.value != old.field.value && _text.text != _label) {
      // While the user types, an empty value is only the start of a new search.
      if (widget.field.value != null || !_typing) _write();
    }
  }

  bool _typing = false;

  void _write() {
    _typing = false;
    _text.value = TextEditingValue(
      text: _label,
      selection: TextSelection.collapsed(offset: _label.length),
    );
  }

  void _leave() {
    if (_focus.hasFocus || !_typing || !widget.field.enabled) return;
    final typed = _text.text.trim();
    final create = widget.field.create;
    if (typed.isNotEmpty && create != null) {
      _typing = false;
      widget.field.onChanged!(create(typed));
    } else {
      _write();
    }
  }

  @override
  void dispose() {
    _focus.dispose();
    _text.dispose();
    super.dispose();
  }

  Future<Iterable<Option<T>>> _find(String text) async {
    final search = widget.field.search;
    // The chosen label is not a search: show everything.
    final query = text == _label ? '' : text.trim();
    if (search == null) {
      final folded = foldText(query);
      return widget.field.options.where(
        (option) => option.enabled && foldText(option.label).contains(folded),
      );
    }
    await Future<void>.delayed(const Duration(milliseconds: 250));
    if (!mounted || _text.text != text) return const [];
    return search(query);
  }

  @override
  Widget build(BuildContext context) => RawAutocomplete<Option<T>>(
    textEditingController: _text,
    focusNode: _focus,
    displayStringForOption: (option) => option.label,
    optionsBuilder: (value) => _find(value.text),
    onSelected: (option) {
      _typing = false;
      widget.field.onChanged!(option);
    },
    fieldViewBuilder: (context, controller, focusNode, submit) => TextField(
      controller: controller,
      focusNode: focusNode,
      enabled: widget.field.enabled,
      style: widget.style,
      decoration: widget.decoration,
      onChanged: (text) {
        _typing = true;
        if (text.isEmpty) widget.field.onChanged!(null);
      },
      onSubmitted: (_) => submit(),
    ),
    optionsViewBuilder: (context, choose, options) => Align(
      alignment: AlignmentDirectional.topStart,
      child: Padding(
        padding: const EdgeInsets.only(top: 4),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 280),
          child: Surface(
            padding: const EdgeInsets.all(4),
            child: ListView.builder(
              padding: EdgeInsets.zero,
              shrinkWrap: true,
              itemCount: options.length,
              itemBuilder: (context, index) {
                final option = options.elementAt(index);
                final current = AutocompleteHighlightedOption.of(context);
                return _Visible(
                  active: index == current,
                  child: ListRow(
                    label: option.label,
                    detail: option.detail,
                    leading: option.icon == null ? null : Icon(option.icon),
                    selected: index == current,
                    onTap: () => choose(option),
                  ),
                );
              },
            ),
          ),
        ),
      ),
    ),
  );
}

/// Keeps the line reached with the arrow keys on the screen.
class _Visible extends StatelessWidget {
  const _Visible({required this.active, required this.child});

  final bool active;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (active) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (context.mounted) {
          unawaited(Scrollable.ensureVisible(context, alignment: 0.5));
        }
      });
    }
    return child;
  }
}

/// Lower case and without the accents of the Latin alphabet, to compare what users type.
String foldText(String text) {
  const accented = 'àáâãäåçèéêëìíîïñòóôõöùúûüýÿ’';
  const plain = "aaaaaaceeeeiiiinooooouuuuyy'";
  final result = StringBuffer();
  for (final letter in text.toLowerCase().split('')) {
    final index = accented.indexOf(letter);
    result.write(index < 0 ? letter : plain[index]);
  }
  return '$result'.replaceAll('œ', 'oe').replaceAll('æ', 'ae');
}

/// One answer among a few that are all visible, as a list or as [buttons].
class ChoiceField<T> extends Field<T> {
  const ChoiceField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    required this.options,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
    this.buttons = false,
  });

  final List<Option<T>> options;
  final bool buttons;

  @override
  Widget build(BuildContext context) => InputDecorator(
    decoration: decoration(context, boxed: false),
    child: buttons
        ? Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final option in options)
                  Semantics(
                    selected: option.value == value,
                    inMutuallyExclusiveGroup: true,
                    child: ActionButton(
                      label: option.label,
                      icon: option.icon,
                      variant: option.value == value
                          ? Variant.filled
                          : Variant.outlined,
                      tone: option.value == value ? Tone.primary : Tone.neutral,
                      onPressed: enabled && option.enabled
                          ? () => onChanged!(option.value)
                          : null,
                    ),
                  ),
              ],
            ),
          )
        : RadioGroup<T>(
            groupValue: value,
            onChanged: (value) => onChanged?.call(value),
            child: Column(
              children: [
                for (final option in options)
                  RadioListTile<T>(
                    value: option.value,
                    enabled: enabled && option.enabled,
                    contentPadding: EdgeInsets.zero,
                    title: Text(option.label),
                    subtitle: option.detail == null
                        ? null
                        : Text(option.detail!),
                  ),
              ],
            ),
          ),
  );
}

/// Yes or no, as a box to check or a [toggle]. With [undecided], null is a third answer.
class CheckField extends Field<bool> {
  const CheckField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    super.help,
    super.error,
    super.required,
    this.toggle = false,
    this.undecided = false,
  }) : assert(!toggle || !undecided, 'A toggle has only two positions.');

  final bool toggle, undecided;

  @override
  Widget build(BuildContext context) => InputDecorator(
    decoration: decoration(context, boxed: false, labelled: false),
    child: toggle
        ? SwitchListTile(
            value: value ?? false,
            onChanged: onChanged,
            contentPadding: EdgeInsets.zero,
            title: Text(fullLabel),
          )
        : CheckboxListTile(
            value: undecided ? value : value ?? false,
            tristate: undecided,
            onChanged: onChanged,
            isError: error != null,
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: Text(fullLabel),
          ),
  );
}

/// A value between two limits, when its exact amount matters little.
class SliderField extends Field<double> {
  const SliderField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    super.help,
    super.error,
    super.required,
    this.min = 0,
    this.max = 100,
    this.divisions,
    this.format,
  });

  final double min, max;
  final int? divisions;

  /// Writes the value for the user. By default, rounded.
  final String Function(double value)? format;

  @override
  Widget build(BuildContext context) {
    final current = (value ?? min).clamp(min, max);
    String write(double value) => format?.call(value) ?? '${value.round()}';
    return InputDecorator(
      decoration: decoration(context, boxed: false),
      child: Row(
        children: [
          Expanded(
            child: Slider(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 14),
              value: current,
              min: min,
              max: max,
              divisions: divisions,
              label: label,
              semanticFormatterCallback: write,
              onChanged: onChanged,
            ),
          ),
          const SizedBox(width: 12),
          Text(write(current)),
        ],
      ),
    );
  }
}

/// A day, chosen in a calendar or typed.
class DateField extends Field<DateTime> {
  const DateField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    required this.first,
    required this.last,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
    this.isAllowed,
  });

  /// The limits of the calendar, included.
  final DateTime first, last;

  /// Refuses some days between the limits.
  final bool Function(DateTime day)? isAllowed;

  Future<void> _pick(BuildContext context) async {
    final today = DateUtils.dateOnly(DateTime.now());
    final start = _within(value ?? today, first, last);
    final date = await showDatePicker(
      context: context,
      firstDate: first,
      lastDate: last,
      // The calendar cannot open on a refused day.
      initialDate: isAllowed?.call(start) ?? true ? start : null,
      selectableDayPredicate: isAllowed,
    );
    if (date != null && context.mounted) onChanged!(date);
  }

  @override
  Widget build(BuildContext context) => _PressBox(
    color: ink(context),
    decoration: decoration(
      context,
      prefix: const Icon(Icons.calendar_today, size: 18),
      suffix: clearButton(context),
    ),
    onTap: enabled ? () => _pick(context) : null,
    child: Text(
      value == null
          ? ''
          : MaterialLocalizations.of(context).formatShortDate(value!),
    ),
  );
}

DateTime _within(DateTime date, DateTime first, DateTime last) =>
    date.isBefore(first)
    ? first
    : date.isAfter(last)
    ? last
    : date;

/// A first and a last day.
class DateRangeField extends Field<DateTimeRange> {
  const DateRangeField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    required this.first,
    required this.last,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
  });

  /// The limits of the calendar, included.
  final DateTime first, last;

  Future<void> _pick(BuildContext context) async {
    final range = await showDateRangePicker(
      context: context,
      firstDate: first,
      lastDate: last,
      currentDate: _within(DateTime.now(), first, last),
      initialDateRange: value,
      // The calendar takes the whole window otherwise, even on a large screen.
      builder: (context, child) => MediaQuery.sizeOf(context).width < 600
          ? child!
          : Center(
              child: ClipRRect(
                borderRadius: ThemeTokens.of(context).corners,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(
                    maxWidth: 480,
                    maxHeight: 640,
                  ),
                  child: child,
                ),
              ),
            ),
    );
    if (range != null && context.mounted) onChanged!(range);
  }

  @override
  Widget build(BuildContext context) {
    final write = MaterialLocalizations.of(context).formatShortDate;
    return _PressBox(
      color: ink(context),
      decoration: decoration(
        context,
        prefix: const Icon(Icons.date_range, size: 18),
        suffix: clearButton(context),
      ),
      onTap: enabled ? () => _pick(context) : null,
      child: Text(
        value == null ? '' : '${write(value!.start)} – ${write(value!.end)}',
      ),
    );
  }
}

/// A time of the day.
class TimeField extends Field<TimeOfDay> {
  const TimeField({
    super.key,
    required super.label,
    required super.value,
    required super.onChanged,
    super.help,
    super.error,
    super.required,
    super.variant,
    super.tone,
  });

  Future<void> _pick(BuildContext context) async {
    final time = await showTimePicker(
      context: context,
      initialTime: value ?? TimeOfDay.now(),
    );
    if (time != null && context.mounted) onChanged!(time);
  }

  @override
  Widget build(BuildContext context) => _PressBox(
    color: ink(context),
    decoration: decoration(
      context,
      prefix: const Icon(Icons.schedule, size: 18),
      suffix: clearButton(context),
    ),
    onTap: enabled ? () => _pick(context) : null,
    child: Text(value?.format(context) ?? ''),
  );
}
