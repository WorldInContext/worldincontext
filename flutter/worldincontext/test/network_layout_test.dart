import 'dart:math';
import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:worldincontext/src/politics/network_layout.dart';

void main() {
  const area = Size(900, 640);

  test('boxes stay inside and never cover each other', () {
    final random = Random(7);
    final boxes = [
      for (var i = 0; i < 50; i++) Size(70 + random.nextDouble() * 110, 32),
    ];
    final links = [
      for (var i = 20; i < 50; i++) ...[(i % 20, i), ((i * 7) % 20, i)],
    ];
    final places = placeBoxes(boxes, links, area);
    expect(places, placeBoxes(boxes, links, area), reason: 'always the same');
    final drawn = [
      for (final (i, place) in places.indexed)
        Rect.fromCenter(
          center: place,
          width: boxes[i].width,
          height: boxes[i].height,
        ),
    ];
    for (final (i, box) in drawn.indexed) {
      expect((Offset.zero & area).expandToInclude(box), Offset.zero & area);
      for (final other in drawn.skip(i + 1)) {
        expect(box.overlaps(other), isFalse, reason: '$box and $other');
      }
    }
  });

  test('what is linked is closer than what is not', () {
    final places = placeBoxes(List.filled(6, const Size(80, 32)), const [
      (0, 1),
      (0, 2),
      (3, 4),
      (3, 5),
    ], area);
    double between(int a, int b) => (places[a] - places[b]).distance;
    expect(between(0, 1), lessThan(between(0, 4)));
    expect(between(3, 4), lessThan(between(3, 1)));
  });

  test('nothing, or too much for the area, does not fail', () {
    expect(placeBoxes(const [], const [], area), isEmpty);
    final places = placeBoxes(List.filled(12, const Size(200, 32)), const [
      (0, 1),
    ], const Size(100, 60));
    expect(places.every((place) => place.isFinite), isTrue);
  });
}
