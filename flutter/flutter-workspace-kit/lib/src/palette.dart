import 'package:flutter/foundation.dart';
import 'package:flutter/painting.dart';

import 'colors.dart';

/// What a widget expresses. The palette gives its colour.
enum Tone { neutral, primary, secondary, success, warning, danger, info }

/// The colours of a theme in one brightness.
@immutable
class Palette {
  /// Computes every colour that is not given from those that are.
  ///
  /// A colour you pass is kept as it is, and the others adapt to it: with another [surface],
  /// the text and the borders stay readable. Nothing corrects the colours you pass, so check
  /// them with [contrastProblems].
  factory Palette(
    Color primary,
    Color secondary,
    Brightness brightness, {
    Color? background,
    Color? surface,
    Color? subtle,
    Color? text,
    Color? mutedText,
    Color? border,
    Color? outline,
    Color? success,
    Color? warning,
    Color? danger,
    Color? info,
  }) {
    final dark = brightness == Brightness.dark;
    final base = dark ? const Color(0xFF0B0D10) : const Color(0xFFFFFFFF);
    // Given only one of the two, the other stays close, so that a text reads on both.
    final page = background;
    background ??= surface == null
        ? mix(base, primary, dark ? 0.06 : 0.05)
        : mix(surface, primary, 0.04);
    surface ??= page == null
        ? mix(base, primary, dark ? 0.12 : 0.01)
        : mix(page, primary, 0.04);
    subtle ??= mix(surface, primary, dark ? 0.14 : 0.08);
    final backgrounds = [background, surface, subtle];

    text ??= readableOn(
      backgrounds,
      mix(blackOrWhiteOn(backgrounds), secondary, 0.2),
      minimum: 7,
    );
    mutedText ??= readableOn(backgrounds, mix(text, surface, 0.35));
    border ??= mix(surface, text, 0.18);
    outline ??= readableOn(backgrounds, mix(surface, text, 0.4), minimum: 3);

    // A brand colour is kept, unless it would disappear in the page.
    Color visible(Color color) =>
        readableOn([background!, surface!], color, minimum: 1.6);
    return Palette._(
      brightness: brightness,
      primary: visible(primary),
      secondary: visible(secondary),
      background: background,
      surface: surface,
      subtle: subtle,
      text: text,
      mutedText: mutedText,
      border: border,
      outline: outline,
      success: success ?? readableOn(backgrounds, const Color(0xFF2E9E5B)),
      warning: warning ?? readableOn(backgrounds, const Color(0xFFC98A0C)),
      danger: danger ?? readableOn(backgrounds, const Color(0xFFD9363E)),
      info: info ?? readableOn(backgrounds, const Color(0xFF2F7FD6)),
    );
  }

  const Palette._({
    required this.brightness,
    required this.primary,
    required this.secondary,
    required this.background,
    required this.surface,
    required this.subtle,
    required this.text,
    required this.mutedText,
    required this.border,
    required this.outline,
    required this.success,
    required this.warning,
    required this.danger,
    required this.info,
  });

  /// Between two palettes, to animate a change of theme.
  factory Palette.lerp(Palette a, Palette b, double t) {
    Color between(Color Function(Palette) of) => Color.lerp(of(a), of(b), t)!;
    return Palette._(
      brightness: t < 0.5 ? a.brightness : b.brightness,
      primary: between((p) => p.primary),
      secondary: between((p) => p.secondary),
      background: between((p) => p.background),
      surface: between((p) => p.surface),
      subtle: between((p) => p.subtle),
      text: between((p) => p.text),
      mutedText: between((p) => p.mutedText),
      border: between((p) => p.border),
      outline: between((p) => p.outline),
      success: between((p) => p.success),
      warning: between((p) => p.warning),
      danger: between((p) => p.danger),
      info: between((p) => p.info),
    );
  }

  final Brightness brightness;

  /// The two colours of the brand. They fill things; for text, use [readable].
  final Color primary, secondary;

  /// Behind everything.
  final Color background;

  /// Panels, menus and dialogs.
  final Color surface;

  /// Areas that stand out a little from [surface].
  final Color subtle;

  final Color text, mutedText;

  /// Decorative lines.
  final Color border;

  /// Lines that are needed to see a control.
  final Color outline;

  final Color success, warning, danger, info;

  /// The colour of [tone].
  Color tone(Tone tone) => switch (tone) {
    Tone.neutral => text,
    Tone.primary => primary,
    Tone.secondary => secondary,
    Tone.success => success,
    Tone.warning => warning,
    Tone.danger => danger,
    Tone.info => info,
  };

  /// [color], adjusted until it can be used for text anywhere in the page.
  Color readable(Color color) =>
      readableOn([background, surface, subtle], color);

  /// The texts and outlines that do not reach the contrast of WCAG AA; empty if all is well.
  ///
  /// Only colours passed by hand can cause one. Check it in a test for each of your themes.
  List<String> contrastProblems() {
    final backgrounds = {
      'background': background,
      'surface': surface,
      'subtle': subtle,
    };
    return [
      for (final (name, color, minimum) in [
        ('text', text, 4.5),
        ('mutedText', mutedText, 4.5),
        ('outline', outline, 3.0),
        ('success', success, 4.5),
        ('warning', warning, 4.5),
        ('danger', danger, 4.5),
        ('info', info, 4.5),
      ])
        for (final MapEntry(:key, :value) in backgrounds.entries)
          if (contrastRatio(color, value) case final ratio when ratio < minimum)
            '$name on $key: ${ratio.toStringAsFixed(2)}, needs $minimum',
    ];
  }

  List<Object> get _values => [
    brightness, primary, secondary, background, surface, subtle, text, //
    mutedText, border, outline, success, warning, danger, info,
  ];

  @override
  bool operator ==(Object other) =>
      other is Palette && listEquals(other._values, _values);

  @override
  int get hashCode => Object.hashAll(_values);
}
