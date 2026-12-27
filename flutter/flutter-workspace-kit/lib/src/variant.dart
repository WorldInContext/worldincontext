import 'package:flutter/foundation.dart';
import 'package:flutter/painting.dart';

import 'colors.dart';
import 'palette.dart';
import 'theme.dart';

/// How a surface or a control is drawn.
@immutable
class Look {
  const Look({
    required this.foreground,
    this.background = const Color(0x00000000),
    this.side = BorderSide.none,
    this.corners = BorderRadius.zero,
    this.blur = 0,
  });

  /// Text and icons.
  final Color foreground;

  final Color background;
  final BorderSide side;
  final BorderRadius corners;

  /// Blurs what is behind a translucent [background].
  final double blur;

  Look copyWith({
    Color? foreground,
    Color? background,
    BorderSide? side,
    BorderRadius? corners,
    double? blur,
  }) => Look(
    foreground: foreground ?? this.foreground,
    background: background ?? this.background,
    side: side ?? this.side,
    corners: corners ?? this.corners,
    blur: blur ?? this.blur,
  );

  @override
  bool operator ==(Object other) =>
      other is Look &&
      other.foreground == foreground &&
      other.background == background &&
      other.side == side &&
      other.corners == corners &&
      other.blur == blur;

  @override
  int get hashCode => Object.hash(foreground, background, side, corners, blur);
}

/// A way to draw any widget of this package, from the tokens of the theme and a [Tone].
///
/// It is a function rather than a fixed list, so an application adds its own:
///
/// ```dart
/// final ticket = Variant.tonal.adapt(
///   (look, tokens) => look.copyWith(corners: BorderRadius.zero),
/// );
/// ```
@immutable
class Variant {
  const Variant(this.resolve);

  final Look Function(ThemeTokens tokens, Tone tone) resolve;

  /// Text alone.
  static const plain = Variant(_plain);

  /// A line around.
  static const outlined = Variant(_outlined);

  /// A light fill.
  static const tonal = Variant(_tonal);

  /// The full colour.
  static const filled = Variant(_filled);

  /// Translucent, over a map or an image.
  static const glass = Variant(_glass);

  /// The box of an input: a line strong enough to be seen on its own.
  static const field = Variant(_field);

  /// A variant that changes the result of this one.
  Variant adapt(Look Function(Look look, ThemeTokens tokens) change) =>
      Variant((tokens, tone) => change(resolve(tokens, tone), tokens));

  static Look _plain(ThemeTokens tokens, Tone tone) => Look(
    foreground: tokens.palette.readable(tokens.palette.tone(tone)),
    corners: tokens.corners,
  );

  static Look _outlined(ThemeTokens tokens, Tone tone) {
    final colors = tokens.palette;
    final accent = colors.readable(colors.tone(tone));
    return Look(
      foreground: accent,
      background: colors.surface,
      side: tokens.side(tone == Tone.neutral ? colors.border : accent),
      corners: tokens.corners,
    );
  }

  static Look _tonal(ThemeTokens tokens, Tone tone) {
    final colors = tokens.palette;
    final accent = colors.tone(tone);
    final background = tone == Tone.neutral
        ? colors.subtle
        : mix(colors.surface, accent, 0.16);
    return Look(
      foreground: readableOn([background], accent),
      background: background,
      corners: tokens.corners,
    );
  }

  static Look _filled(ThemeTokens tokens, Tone tone) {
    final accent = tokens.palette.tone(tone);
    return Look(
      foreground: blackOrWhiteOn([accent]),
      background: accent,
      corners: tokens.corners,
    );
  }

  static Look _glass(ThemeTokens tokens, Tone tone) {
    final look = _outlined(tokens, tone);
    return look.copyWith(
      background: look.background.withValues(alpha: 0.86),
      blur: 14,
    );
  }

  static Look _field(ThemeTokens tokens, Tone tone) {
    final colors = tokens.palette;
    final look = _outlined(tokens, tone);
    return tone == Tone.neutral
        ? look.copyWith(side: tokens.side(colors.outline))
        : look;
  }
}
