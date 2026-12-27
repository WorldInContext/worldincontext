import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'colors.dart';
import 'palette.dart';
import 'theme.dart';

/// The colours of numbers put into classes, for a map or a table.
///
/// They are computed from the theme, so that the lowest numbers stay close to the page and the
/// highest stand out, in light as in dark. With [low], the scale has two sides, such as a
/// decrease and an increase. They meet at 0, or in the middle if every number has the same sign.
@immutable
class ColorScale {
  /// [limits] is where each colour starts after the first one, in increasing order.
  factory ColorScale(
    Palette palette, {
    required List<num> limits,
    Color? high,
    Color? low,
  }) {
    final last = limits.length;
    final center = _center(limits);
    Color at(int step) {
      final place = last == 0 ? 1.0 : step / last;
      if (low == null) return _strength(palette, high, 0.2 + 0.8 * place);
      final distance = step - center;
      final longest = math.max(center, last - center);
      return _strength(
        palette,
        distance < 0 ? low : high,
        longest == 0 ? 0 : distance.abs() / longest,
      );
    }

    return ColorScale._(limits, [
      for (var step = 0; step <= last; step++) at(step),
    ]);
  }

  const ColorScale._(this.limits, this.colors);

  final List<num> limits;

  /// One more than [limits], from the lowest numbers to the highest.
  final List<Color> colors;

  /// A number equal to a limit is above it.
  Color colorOf(num value) =>
      colors[limits.where((limit) => limit <= value).length];

  /// The class where the two sides meet, or a half when they meet at a limit.
  static double _center(List<num> limits) {
    if (limits.isEmpty || limits.first > 0 || limits.last < 0) {
      return limits.length / 2;
    }
    final zero = limits.indexOf(0);
    return zero < 0
        ? limits.where((limit) => limit < 0).length.toDouble()
        : zero + 0.5;
  }

  /// From the page, through [color], to a colour that stands out even more.
  static Color _strength(Palette palette, Color? color, double strength) {
    final full = color ?? palette.primary;
    final strongest = mix(full, palette.text, 0.45);
    // A colour close to that of the text is already the strongest.
    final whole =
        contrastRatio(strongest, palette.surface) >
            contrastRatio(full, palette.surface) * 1.3
        ? 0.67
        : 1.0;
    return strength <= whole
        ? mix(palette.surface, full, strength / whole)
        : mix(full, strongest, (strength - whole) / (1 - whole));
  }
}

/// What the colours of a [ColorScale] mean.
class ScaleLegend extends StatelessWidget {
  const ScaleLegend({
    super.key,
    required this.scale,
    required this.format,
    this.classWidth = 48,
  });

  final ColorScale scale;

  /// Writes a limit. A short text is best: it has the width of a class.
  final String Function(num limit) format;

  /// Reduced when the place is missing.
  final double classWidth;

  @override
  Widget build(BuildContext context) {
    final tokens = ThemeTokens.of(context);
    return LayoutBuilder(
      builder: (context, constraints) {
        final count = scale.colors.length;
        final width = (constraints.maxWidth / count).clamp(0.0, classWidth);
        return Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 2,
          children: [
            Container(
              decoration: BoxDecoration(
                border: Border.all(color: tokens.palette.outline),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  for (final color in scale.colors)
                    Container(
                      width: width - 2 / count,
                      height: 12,
                      color: color,
                    ),
                ],
              ),
            ),
            if (scale.limits.isNotEmpty)
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SizedBox(width: width / 2),
                  for (final limit in scale.limits)
                    SizedBox(
                      width: width,
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        child: Text(
                          format(limit),
                          style: const TextStyle(fontSize: 11),
                        ),
                      ),
                    ),
                ],
              ),
          ],
        );
      },
    );
  }
}
