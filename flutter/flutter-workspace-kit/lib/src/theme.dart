import 'dart:ui' show lerpDouble;

import 'package:material_ui/material_ui.dart';

import 'colors.dart';
import 'palette.dart';

/// Computes the colours of a theme from its two main colours.
typedef PaletteBuilder = Palette Function(
  Color primary,
  Color secondary,
  Brightness brightness,
);

/// Computes extra theme data, such as the colours of a map, from the finished tokens.
typedef ExtensionBuilder = ThemeExtension<dynamic> Function(ThemeTokens tokens);

/// A look, in light and dark: two colours, shapes, and how the rest is computed.
@immutable
class WorkspaceTheme {
  const WorkspaceTheme({
    required this.id,
    required this.label,
    required this.primary,
    required this.secondary,
    this.radius = 8,
    this.borderWidth = 1,
    this.spacing = 8,
    this.palette = Palette.new,
    this.extensions = const [],
  }) : assert(radius >= 0 && borderWidth >= 0 && spacing >= 0);

  /// Stable, since it is saved in the preferences of the user.
  final String id;

  /// Name shown to the user.
  final String label;

  final Color primary, secondary;

  /// Corners, lines and gaps, in logical pixels.
  final double radius, borderWidth, spacing;

  /// By default [Palette.new], which computes everything.
  final PaletteBuilder palette;

  final List<ExtensionBuilder> extensions;

  WorkspaceTheme copyWith({
    String? id,
    String? label,
    Color? primary,
    Color? secondary,
    double? radius,
    double? borderWidth,
    double? spacing,
    PaletteBuilder? palette,
    List<ExtensionBuilder>? extensions,
  }) => WorkspaceTheme(
    id: id ?? this.id,
    label: label ?? this.label,
    primary: primary ?? this.primary,
    secondary: secondary ?? this.secondary,
    radius: radius ?? this.radius,
    borderWidth: borderWidth ?? this.borderWidth,
    spacing: spacing ?? this.spacing,
    palette: palette ?? this.palette,
    extensions: extensions ?? this.extensions,
  );

  ThemeTokens tokens(Brightness brightness) => ThemeTokens(
    palette: palette(primary, secondary, brightness),
    radius: radius,
    borderWidth: borderWidth,
    spacing: spacing,
  );

  /// The Material theme, so that the widgets of Flutter follow this look too.
  ThemeData data(Brightness brightness) {
    final tokens = this.tokens(brightness);
    final colors = tokens.palette;
    final primary = colors.readable(colors.primary);
    final secondary = colors.readable(colors.secondary);
    Color on(Color color) => blackOrWhiteOn([color]);
    final shape = RoundedRectangleBorder(borderRadius: tokens.corners);
    final outlined = shape.copyWith(side: tokens.side(colors.border));
    return ThemeData(
      colorScheme: ColorScheme(
        brightness: brightness,
        primary: primary,
        onPrimary: on(primary),
        primaryContainer: colors.primary,
        onPrimaryContainer: on(colors.primary),
        secondary: secondary,
        onSecondary: on(secondary),
        secondaryContainer: colors.secondary,
        onSecondaryContainer: on(colors.secondary),
        error: colors.danger,
        onError: on(colors.danger),
        surface: colors.surface,
        onSurface: colors.text,
        onSurfaceVariant: colors.mutedText,
        surfaceContainerLowest: colors.surface,
        surfaceContainerLow: colors.surface,
        surfaceContainer: colors.surface,
        surfaceContainerHigh: colors.surface,
        surfaceContainerHighest: colors.subtle,
        surfaceTint: Colors.transparent,
        outline: colors.outline,
        outlineVariant: colors.border,
        inverseSurface: colors.text,
        onInverseSurface: colors.surface,
      ),
      scaffoldBackgroundColor: colors.background,
      cardTheme: CardThemeData(shape: outlined, elevation: 0),
      dialogTheme: DialogThemeData(shape: outlined),
      datePickerTheme: DatePickerThemeData(shape: outlined),
      timePickerTheme: TimePickerThemeData(shape: outlined),
      dividerTheme: DividerThemeData(
        color: colors.border,
        thickness: borderWidth,
        space: borderWidth,
      ),
      inputDecorationTheme: InputDecorationTheme(
        border: OutlineInputBorder(borderRadius: tokens.corners),
      ),
      popupMenuTheme: PopupMenuThemeData(shape: outlined),
      menuTheme: MenuThemeData(
        style: MenuStyle(
          backgroundColor: WidgetStatePropertyAll(colors.surface),
          shape: WidgetStatePropertyAll(outlined),
        ),
      ),
      tooltipTheme: TooltipThemeData(
        decoration: BoxDecoration(
          color: colors.text,
          borderRadius: tokens.corners,
        ),
        textStyle: TextStyle(color: on(colors.text), fontSize: 12),
        waitDuration: const Duration(milliseconds: 400),
      ),
      segmentedButtonTheme: SegmentedButtonThemeData(
        style: ButtonStyle(shape: WidgetStatePropertyAll(shape)),
      ),
      extensions: [tokens, for (final build in extensions) build(tokens)],
    );
  }
}

/// The values of the current theme. Read them with [ThemeTokens.of].
@immutable
class ThemeTokens extends ThemeExtension<ThemeTokens> {
  const ThemeTokens({
    required this.palette,
    required this.radius,
    required this.borderWidth,
    required this.spacing,
  });

  /// The tokens of the closest [WorkspaceTheme].
  static ThemeTokens of(BuildContext context) {
    final tokens = Theme.of(context).extension<ThemeTokens>();
    assert(tokens != null, 'Use WorkspaceTheme.data as the theme of the app.');
    return tokens!;
  }

  final Palette palette;
  final double radius, borderWidth, spacing;

  BorderRadius get corners => BorderRadius.circular(radius);

  BorderSide side(Color color, [double? width]) => (width ?? borderWidth) == 0
      ? BorderSide.none
      : BorderSide(color: color, width: width ?? borderWidth);

  @override
  ThemeTokens copyWith({
    Palette? palette,
    double? radius,
    double? borderWidth,
    double? spacing,
  }) => ThemeTokens(
    palette: palette ?? this.palette,
    radius: radius ?? this.radius,
    borderWidth: borderWidth ?? this.borderWidth,
    spacing: spacing ?? this.spacing,
  );

  @override
  ThemeTokens lerp(ThemeTokens? other, double t) => other == null
      ? this
      : ThemeTokens(
          palette: Palette.lerp(palette, other.palette, t),
          radius: lerpDouble(radius, other.radius, t)!,
          borderWidth: lerpDouble(borderWidth, other.borderWidth, t)!,
          spacing: lerpDouble(spacing, other.spacing, t)!,
        );
}

/// Themes to start from.
abstract final class WorkspaceThemes {
  static const atlas = WorkspaceTheme(
    id: 'atlas',
    label: 'Atlas',
    primary: Color(0xFF1F6FB2),
    secondary: Color(0xFF0E7C7B),
  );

  static const aurora = WorkspaceTheme(
    id: 'aurora',
    label: 'Aurora',
    primary: Color(0xFF6C4CE0),
    secondary: Color(0xFF12A594),
    radius: 18,
  );

  static const sepia = WorkspaceTheme(
    id: 'sepia',
    label: 'Sepia',
    primary: Color(0xFF9A5B22),
    secondary: Color(0xFF5B4636),
    radius: 3,
    palette: _sepia,
  );

  /// Black and white with thick lines, for the strongest contrast.
  static const mono = WorkspaceTheme(
    id: 'mono',
    label: 'Mono',
    primary: Color(0xFF000000),
    secondary: Color(0xFF444444),
    radius: 0,
    borderWidth: 2,
    palette: _mono,
  );

  static const all = [atlas, aurora, sepia, mono];

  static Palette _sepia(Color primary, Color secondary, Brightness brightness) {
    final dark = brightness == Brightness.dark;
    return Palette(
      primary,
      secondary,
      brightness,
      background: dark ? const Color(0xFF1C1611) : const Color(0xFFF3E9D7),
      surface: dark ? const Color(0xFF271F18) : const Color(0xFFFBF5E9),
    );
  }

  static Palette _mono(Color primary, Color secondary, Brightness brightness) {
    final dark = brightness == Brightness.dark;
    final page = dark ? Colors.black : Colors.white;
    final ink = dark ? Colors.white : Colors.black;
    return Palette(
      dark ? Colors.white : primary,
      dark ? const Color(0xFFCCCCCC) : secondary,
      brightness,
      background: page,
      surface: page,
      text: ink,
      border: ink,
      outline: ink,
    );
  }
}
