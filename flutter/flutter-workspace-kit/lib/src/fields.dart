import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'colors.dart';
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

  /// The box around the input, with its label, its help and its error.
  InputDecoration decoration(
    BuildContext context, {
    String? hint,
    Widget? prefix,
    Widget? suffix,
  }) {
    final tokens = ThemeTokens.of(context);
    final colors = tokens.palette;
    final look = variant.resolve(tokens, tone);
    final danger = colors.readable(colors.danger);
    final fill = enabled ? look.background : colors.subtle;
    // A transparent fill shows the surface below.
    final behind = [if (fill.a > 0.5) fill else colors.surface];
    final muted = readableOn(behind, colors.mutedText);
    InputBorder line(BorderSide side) =>
        _BoxBorder(borderRadius: look.corners, borderSide: side);
    final thick = math.max<double>(2, tokens.borderWidth + 1);
    final focused = line(
      BorderSide(color: colors.readable(colors.primary), width: thick),
    );
    return InputDecoration(
      labelText: fullLabel,
      helperText: help,
      errorText: error,
      hintText: hint,
      prefixIcon: prefix,
      suffixIcon: suffix,
      helperMaxLines: 4,
      errorMaxLines: 4,
      enabled: enabled,
      filled: true,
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
      contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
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

/// A text box that shows the text of its parent, but does not disturb the user who types.
class _TextBox extends StatefulWidget {
  const _TextBox({
    required this.text,
    required this.onChanged,
    required this.decoration,
    required this.style,
    this.lines = 1,
    this.secret = false,
    this.maxLength,
    this.keyboardType,
    this.autofillHints,
    this.formatters = const [],
    this.autofocus = false,
    this.focusNode,
    this.onSubmitted,
  });

  final String text;

  final ValueChanged<String?>? onChanged;
  final InputDecoration Function(bool hidden, VoidCallback toggle) decoration;
  final TextStyle style;
  final int lines;
  final bool secret;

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
    if (_text.text == widget.text) return;
    _text.value = TextEditingValue(
      text: widget.text,
      selection: TextSelection.collapsed(offset: widget.text.length),
    );
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TextField(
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
  );
}

/// One of the answers of a [SelectField].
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

  /// Moves the keyboard to the first line, once it is there. Not for a user who touches the
  /// screen: they do not need it.
  void _focusStart() {
    if (FocusManager.instance.highlightMode != FocusHighlightMode.traditional) {
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_start.context?.mounted ?? false) _start.requestFocus();
    });
  }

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
      onOpen: _focusStart,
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

/// One answer in a menu.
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
