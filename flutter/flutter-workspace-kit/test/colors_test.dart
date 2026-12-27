import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  test('contrast is the one of WCAG', () {
    expect(contrastRatio(Colors.black, Colors.white), closeTo(21, 0.01));
    expect(
      contrastRatio(const Color(0xFF777777), Colors.white),
      closeTo(4.48, 0.01),
    );
  });

  test('a readable colour is kept, another one is moved just enough', () {
    const navy = Color(0xFF273583);
    expect(readableOn([Colors.white], navy), navy);

    const mint = Color(0xFF69DFA4);
    final darker = readableOn([Colors.white], mint);
    expect(contrastRatio(darker, Colors.white), inInclusiveRange(4.5, 4.8));
  });

  test('without a possible answer, the better of black and white is used', () {
    expect(
      readableOn([Colors.black, Colors.white], Colors.red, minimum: 7),
      anyOf(Colors.black, Colors.white),
    );
  });

  test('any two colours give a readable palette, in light and dark', () {
    final random = Random(1);
    Color color() => Color(0xFF000000 | random.nextInt(1 << 24));
    for (var i = 0; i < 500; i++) {
      final (primary, secondary) = (color(), color());
      for (final brightness in Brightness.values) {
        final palette = Palette(primary, secondary, brightness);
        final reason = '$primary $secondary $brightness';
        expect(palette.contrastProblems(), isEmpty, reason: reason);

        final tokens = const WorkspaceTheme(
          id: 'test',
          label: 'Test',
          primary: Colors.black,
          secondary: Colors.black,
        ).tokens(brightness).copyWith(palette: palette);
        for (final variant in const [
          Variant.plain,
          Variant.outlined,
          Variant.tonal,
          Variant.filled,
        ]) {
          for (final tone in Tone.values) {
            final look = variant.resolve(tokens, tone);
            final background = look.background.a == 0
                ? palette.surface
                : look.background;
            expect(
              contrastRatio(look.foreground, background),
              greaterThanOrEqualTo(4.5),
              reason: '$reason $tone',
            );
          }
        }
      }
    }
  });

  test('a given colour is kept, and the others adapt to it', () {
    const navy = Color(0xFF102040);
    for (final palette in [
      Palette(Colors.teal, Colors.orange, Brightness.light, surface: navy),
      Palette(Colors.teal, Colors.orange, Brightness.light, background: navy),
    ]) {
      expect([palette.surface, palette.background], contains(navy));
      expect(palette.text.computeLuminance(), greaterThan(0.5));
      expect(palette.contrastProblems(), isEmpty);
    }
  });

  test('a colour given by hand that cannot be read is reported', () {
    final palette = Palette(
      Colors.teal,
      Colors.orange,
      Brightness.light,
      text: const Color(0xFFDDDDDD),
    );
    expect(palette.contrastProblems(), hasLength(3));
    expect(palette.contrastProblems().first, startsWith('text on background'));
  });
}
