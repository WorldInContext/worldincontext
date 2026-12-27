import 'dart:ui' show ImageFilter;

import 'package:material_ui/material_ui.dart';

import 'palette.dart';
import 'theme.dart';
import 'variant.dart';

/// The size of a control.
enum ControlSize {
  small(32, 13, 16),
  normal(40, 14, 18),
  large(48, 16, 22);

  const ControlSize(this.height, this.fontSize, this.iconSize);

  final double height, fontSize, iconSize;
}

/// A box drawn by a [Variant]. The other widgets are built on it.
class Surface extends StatelessWidget {
  const Surface({
    super.key,
    required this.child,
    this.variant = Variant.outlined,
    this.tone = Tone.neutral,
    this.padding,
  });

  final Widget child;
  final Variant variant;
  final Tone tone;

  /// By default, twice the spacing of the theme.
  final EdgeInsetsGeometry? padding;

  @override
  Widget build(BuildContext context) {
    final tokens = ThemeTokens.of(context);
    final look = variant.resolve(tokens, tone);
    final box = Material(
      color: look.background,
      textStyle: TextStyle(color: look.foreground),
      shape: RoundedRectangleBorder(
        borderRadius: look.corners,
        side: look.side,
      ),
      clipBehavior: Clip.antiAlias,
      child: IconTheme.merge(
        data: IconThemeData(color: look.foreground),
        child: Padding(
          padding: padding ?? EdgeInsets.all(tokens.spacing * 2),
          child: child,
        ),
      ),
    );
    if (look.blur == 0) return box;
    return ClipRRect(
      borderRadius: look.corners,
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: look.blur, sigmaY: look.blur),
        child: box,
      ),
    );
  }
}

/// A button with a label, an icon, or both.
class ActionButton extends StatelessWidget {
  const ActionButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.iconOnly = false,
    this.variant = Variant.filled,
    this.tone = Tone.primary,
    this.size = ControlSize.normal,
    this.focusNode,
    this.autofocus = false,
  }) : assert(!iconOnly || icon != null);

  final String label;

  /// Null disables the button.
  final VoidCallback? onPressed;

  final IconData? icon;

  /// Shows only the icon. The label becomes a tooltip, also read by screen readers.
  final bool iconOnly;

  final Variant variant;
  final Tone tone;
  final ControlSize size;
  final FocusNode? focusNode;
  final bool autofocus;

  @override
  Widget build(BuildContext context) {
    final tokens = ThemeTokens.of(context);
    final colors = tokens.palette;
    final look = variant.resolve(tokens, tone);
    final glyph = Icon(
      icon,
      size: size.iconSize,
      semanticLabel: iconOnly ? label : null,
    );
    final button = TextButton(
      onPressed: onPressed,
      focusNode: focusNode,
      autofocus: autofocus,
      style: ButtonStyle(
        backgroundColor: WidgetStateProperty.resolveWith(
          (states) =>
              states.contains(WidgetState.disabled) && look.background.a > 0
              ? colors.subtle
              : look.background,
        ),
        foregroundColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.disabled)
              ? colors.mutedText
              : look.foreground,
        ),
        overlayColor: WidgetStatePropertyAll(
          look.foreground.withValues(alpha: 0.12),
        ),
        shape: WidgetStateProperty.resolveWith(
          (states) => RoundedRectangleBorder(
            borderRadius: look.corners,
            side: states.contains(WidgetState.focused)
                ? BorderSide(color: colors.text, width: 2)
                : look.side,
          ),
        ),
        minimumSize: WidgetStatePropertyAll(Size.square(size.height)),
        padding: WidgetStatePropertyAll(
          iconOnly
              ? EdgeInsets.zero
              : EdgeInsets.symmetric(horizontal: size.height * 0.4),
        ),
        textStyle: WidgetStatePropertyAll(
          TextStyle(fontSize: size.fontSize, fontWeight: FontWeight.w600),
        ),
        visualDensity: VisualDensity.standard,
      ),
      child: iconOnly
          ? glyph
          : Row(
              mainAxisSize: MainAxisSize.min,
              spacing: tokens.spacing,
              children: [
                if (icon != null) glyph,
                Flexible(child: Text(label)),
              ],
            ),
    );
    return iconOnly
        ? Tooltip(message: label, excludeFromSemantics: true, child: button)
        : button;
  }
}

/// A short status or category.
class Tag extends StatelessWidget {
  const Tag(
    this.label, {
    super.key,
    this.icon,
    this.variant = Variant.tonal,
    this.tone = Tone.neutral,
  });

  final String label;
  final IconData? icon;
  final Variant variant;
  final Tone tone;

  @override
  Widget build(BuildContext context) => Surface(
    variant: variant,
    tone: tone,
    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      spacing: 4,
      children: [
        if (icon != null) Icon(icon, size: 14),
        Flexible(
          child: Text(
            label,
            style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
          ),
        ),
      ],
    ),
  );
}

/// A message about the content next to it.
class Notice extends StatelessWidget {
  const Notice({
    super.key,
    required this.message,
    this.title,
    this.icon,
    this.action,
    this.variant = Variant.tonal,
    this.tone = Tone.info,
  });

  final String message;
  final String? title;
  final IconData? icon;

  /// Usually an [ActionButton].
  final Widget? action;

  final Variant variant;
  final Tone tone;

  @override
  Widget build(BuildContext context) {
    final spacing = ThemeTokens.of(context).spacing;
    return Surface(
      variant: variant,
      tone: tone,
      padding: EdgeInsets.all(spacing * 1.5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: spacing,
        children: [
          if (icon != null) Icon(icon, size: 20),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: spacing / 2,
              children: [
                if (title case final title?)
                  Text(
                    title,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                Text(message),
                ?action,
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// A line of a list: icon, label, detail, then anything at the end.
class ListRow extends StatelessWidget {
  const ListRow({
    super.key,
    required this.label,
    this.detail,
    this.leading,
    this.trailing,
    this.onTap,
    this.selected = false,
  });

  final String label;
  final String? detail;
  final Widget? leading, trailing;

  /// Null for a line that does nothing. It stays readable.
  final VoidCallback? onTap;

  final bool selected;

  @override
  Widget build(BuildContext context) {
    final tokens = ThemeTokens.of(context);
    final colors = tokens.palette;
    final look = (selected ? Variant.tonal : Variant.plain).resolve(
      tokens,
      selected ? Tone.primary : Tone.neutral,
    );
    return Semantics(
      selected: selected,
      child: Material(
        color: look.background,
        borderRadius: look.corners,
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 48),
            child: Padding(
              padding: EdgeInsets.symmetric(
                horizontal: tokens.spacing * 1.5,
                vertical: tokens.spacing,
              ),
              child: IconTheme.merge(
                data: IconThemeData(color: look.foreground, size: 20),
                child: Row(
                  spacing: tokens.spacing * 1.5,
                  children: [
                    ?leading,
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(label, style: TextStyle(color: look.foreground)),
                          if (detail case final detail?)
                            Text(
                              detail,
                              style: TextStyle(
                                fontSize: 12,
                                color: selected
                                    ? look.foreground
                                    : colors.mutedText,
                              ),
                            ),
                        ],
                      ),
                    ),
                    ?trailing,
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
