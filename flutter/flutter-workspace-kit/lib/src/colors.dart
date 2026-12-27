import 'package:flutter/painting.dart';

/// [weight] parts of [color] over [base]: 0 is [base], 1 is [color].
///
/// The result is rounded to 8 bits per channel, as on screen, so that a contrast computed from
/// it is the one people see.
Color mix(Color base, Color color, double weight) =>
    Color(Color.lerp(base, color, weight)!.toARGB32());

/// The WCAG contrast ratio between two opaque colours, from 1 to 21.
double contrastRatio(Color a, Color b) {
  final first = a.computeLuminance();
  final second = b.computeLuminance();
  return first > second
      ? (first + 0.05) / (second + 0.05)
      : (second + 0.05) / (first + 0.05);
}

double _worstContrast(Color color, List<Color> backgrounds) => backgrounds
    .map((background) => contrastRatio(color, background))
    .reduce((a, b) => a < b ? a : b);

/// Black or white, whichever reads better on every one of [backgrounds].
Color blackOrWhiteOn(List<Color> backgrounds) {
  const black = Color(0xFF000000);
  const white = Color(0xFFFFFFFF);
  return _worstContrast(black, backgrounds) >=
          _worstContrast(white, backgrounds)
      ? black
      : white;
}

/// The colour closest to [color] that reads on every one of [backgrounds].
///
/// It moves towards black or white until the contrast reaches [minimum]: 4.5 for text and 3
/// for large text and outlines, by WCAG AA. If the backgrounds are too different for that, the
/// result is the better of black and white.
Color readableOn(List<Color> backgrounds, Color color, {double minimum = 4.5}) {
  const steps = 64;
  final target = blackOrWhiteOn(backgrounds);
  for (var step = 0; step < steps; step++) {
    final candidate = mix(color, target, step / steps);
    if (_worstContrast(candidate, backgrounds) >= minimum) return candidate;
  }
  return target;
}
