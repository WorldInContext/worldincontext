import 'dart:math';
import 'dart:ui';

/// Where to draw linked boxes in [area], so that those that are linked are close and none covers
/// another. Gives the centre of each box. The same boxes always have the same places.
///
/// If there are too many boxes for [area], some may still touch.
List<Offset> placeBoxes(List<Size> boxes, List<(int, int)> links, Size area) {
  if (boxes.isEmpty) return const [];
  final random = Random(1);
  final count = boxes.length;
  final degrees = List.filled(count, 0);
  for (final (a, b) in links) {
    degrees[a]++;
    degrees[b]++;
  }
  // The distance between boxes that would fill the area.
  final step = sqrt(area.width * area.height / count);
  var best = const <Offset>[];
  int? fewest;
  for (var attempt = 0; attempt < 12; attempt++) {
    final places = [
      for (var i = 0; i < count; i++)
        Offset(
          area.width * (0.1 + 0.8 * random.nextDouble()),
          area.height * (0.1 + 0.8 * random.nextDouble()),
        ),
    ];
    _pull(places, boxes, links, degrees, area, step);
    _separate(places, boxes, area);
    // The fewer links cross, the easier it is to follow one.
    final crossed = _crossings(places, links);
    if (fewest == null || crossed < fewest) {
      fewest = crossed;
      best = places;
    }
  }
  return best;
}

int _crossings(List<Offset> places, List<(int, int)> links) {
  bool left(Offset a, Offset b, Offset c) =>
      (b.dx - a.dx) * (c.dy - a.dy) > (b.dy - a.dy) * (c.dx - a.dx);
  var crossings = 0;
  for (final (i, one) in links.indexed) {
    final (a, b) = (places[one.$1], places[one.$2]);
    for (final other in links.skip(i + 1)) {
      if ({one.$1, one.$2, other.$1, other.$2}.length < 4) continue;
      final (c, d) = (places[other.$1], places[other.$2]);
      if (left(a, b, c) != left(a, b, d) && left(c, d, a) != left(c, d, b)) {
        crossings++;
      }
    }
  }
  return crossings;
}

/// The links pull and the boxes push, less and less.
void _pull(
  List<Offset> places,
  List<Size> boxes,
  List<(int, int)> links,
  List<int> degrees,
  Size area,
  double step,
) {
  const rounds = 300;
  final centre = area.center(Offset.zero);
  for (var round = 0; round < rounds; round++) {
    final forces = List.filled(places.length, Offset.zero);
    for (var i = 0; i < places.length; i++) {
      for (var j = i + 1; j < places.length; j++) {
        final gap = places[i] - places[j];
        // The boxes are wider than high.
        final squared = gap.dx * gap.dx / 2 + gap.dy * gap.dy + 1;
        final push = gap * (step * step * 0.12 / squared);
        forces[i] += push;
        forces[j] -= push;
      }
    }
    for (final (a, b) in links) {
      final gap = places[a] - places[b];
      final pull = gap * (0.5 / sqrt(min(degrees[a], degrees[b])));
      forces[a] -= pull;
      forces[b] += pull;
    }
    final limit = step * 0.4 * (1 - round / rounds) + 0.5;
    for (var i = 0; i < places.length; i++) {
      final towards = centre - places[i];
      final force = forces[i] + Offset(towards.dx * 0.1, towards.dy * 0.2);
      final length = force.distance;
      final move = length > limit ? force * (limit / length) : force;
      places[i] = _inside(places[i] + move, boxes[i], area);
    }
  }
}

/// Moves the boxes that cover each other, by the shortest way.
void _separate(List<Offset> places, List<Size> boxes, Size area) {
  const space = Size(10, 8);
  for (var round = 0; round < 600; round++) {
    var moved = false;
    for (var i = 0; i < places.length; i++) {
      for (var j = i + 1; j < places.length; j++) {
        final gap = places[i] - places[j];
        final x =
            (boxes[i].width + boxes[j].width) / 2 + space.width - gap.dx.abs();
        final y =
            (boxes[i].height + boxes[j].height) / 2 +
            space.height -
            gap.dy.abs();
        if (x <= 0 || y <= 0) continue;
        moved = true;
        final shift = x < y
            ? Offset((x / 2 + 0.5) * (gap.dx < 0 ? -1 : 1), 0)
            : Offset(0, (y / 2 + 0.5) * (gap.dy < 0 ? -1 : 1));
        places[i] = _inside(places[i] + shift, boxes[i], area);
        places[j] = _inside(places[j] - shift, boxes[j], area);
      }
    }
    if (!moved) return;
  }
}

Offset _inside(Offset place, Size box, Size area) {
  double keep(double value, double half, double end) =>
      half * 2 >= end ? end / 2 : value.clamp(half, end - half);
  return Offset(
    keep(place.dx, box.width / 2, area.width),
    keep(place.dy, box.height / 2, area.height),
  );
}
