import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';

import 'map_style.dart';

/// A place where there are things, and how many.
@immutable
class MapMark {
  const MapMark({
    required this.id,
    required this.label,
    required this.point,
    this.count = 1,
    this.icon,
    this.color,
  });

  /// Given back when the user chooses it.
  final String id;

  final String label;
  final LatLng point;

  /// Written in the mark, and added up when marks are drawn as one.
  final int count;

  /// Drawn instead of the number while it would only say 1.
  final IconData? icon;

  /// Tells the subjects of a map apart. Null for the colour of the theme.
  final Color? color;
}

/// Marks that would cover each other, drawn as one. The first has the highest count.
@immutable
class MarkGroup {
  const MarkGroup(this.marks, this.count);

  final List<MapMark> marks;
  final int count;

  /// Null when a number says more.
  IconData? get icon =>
      marks.length == 1 && count == 1 ? marks.first.icon : null;

  /// Those of its marks, each one once. Several of them when it is about several subjects.
  Set<Color?> get colors => {for (final mark in marks) mark.color};

  /// `Paris`, or `Paris + 12` for 13 marks.
  String get label => marks.length == 1
      ? marks.first.label
      : '${marks.first.label} + ${marks.length - 1}';
}

/// Groups the marks closer than [distance] pixels on a map of this [zoom].
///
/// A group is drawn on its first mark, which is thus a real place.
List<MarkGroup> groupMarks(
  List<MapMark> marks, {
  required double zoom,
  required double distance,
  Crs crs = const Epsg3857(),
}) {
  final sorted = [...marks]
    ..sort((a, b) {
      final order = b.count.compareTo(a.count);
      return order == 0 ? a.id.compareTo(b.id) : order;
    });
  final groups = <(Offset, List<MapMark>)>[];
  // The first marks of the groups are in squares, so that only 9 are compared.
  final squares = <(int, int), List<int>>{};
  for (final mark in sorted) {
    final position = crs.latLngToOffset(mark.point, zoom);
    final (x, y) = (position.dx ~/ distance, position.dy ~/ distance);
    int? nearest;
    var best = distance;
    for (var column = x - 1; column <= x + 1; column++) {
      for (var row = y - 1; row <= y + 1; row++) {
        for (final index in squares[(column, row)] ?? const <int>[]) {
          final away = (groups[index].$1 - position).distance;
          if (away < best) (nearest, best) = (index, away);
        }
      }
    }
    if (nearest != null) {
      groups[nearest].$2.add(mark);
    } else {
      squares.putIfAbsent((x, y), () => []).add(groups.length);
      groups.add((position, [mark]));
    }
  }
  return [
    for (final (_, marks) in groups)
      MarkGroup(marks, marks.fold(0, (sum, mark) => sum + mark.count)),
  ];
}

/// The marks of a map. Those too close to each other are drawn as one, until the last zoom.
class MarkLayer extends StatefulWidget {
  const MarkLayer({
    super.key,
    required this.marks,
    required this.onSelected,
    this.onPlaceSelected,
    this.selectedId,
  });

  final List<MapMark> marks;
  final ValueChanged<String> onSelected;

  /// Called with the marks of a single point, in their order: no zoom can part them. Without it,
  /// they are drawn one on the other at the last zoom.
  final ValueChanged<List<MapMark>>? onPlaceSelected;
  final String? selectedId;

  @override
  State<MarkLayer> createState() => _MarkLayerState();
}

class _MarkLayerState extends State<MarkLayer> {
  static const _largest = 52.0;

  /// By zoom. They only change with the marks, not while the map moves.
  final _groups = <int, List<MarkGroup>>{};

  @override
  void didUpdateWidget(MarkLayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!listEquals(oldWidget.marks, widget.marks)) _groups.clear();
  }

  List<MarkGroup> _groupsOf(MapCamera camera) {
    // The marks only spread out until the next whole zoom, so they never touch.
    final zoom = camera.zoom.floor();
    return _groups[zoom] ??= zoom >= (camera.maxZoom ?? double.infinity)
        ? _places()
        : groupMarks(
            widget.marks,
            zoom: zoom.toDouble(),
            distance: _largest + 4,
            crs: camera.crs,
          );
  }

  List<MarkGroup> _places() {
    if (widget.onPlaceSelected == null) {
      return [
        for (final mark in widget.marks) MarkGroup([mark], mark.count),
      ];
    }
    final places = <LatLng, List<MapMark>>{};
    for (final mark in widget.marks) {
      places.putIfAbsent(mark.point, () => []).add(mark);
    }
    return [
      for (final marks in places.values)
        MarkGroup(marks, marks.fold(0, (sum, mark) => sum + mark.count)),
    ];
  }

  void _choose(MapCamera camera, MarkGroup group) {
    if (group.marks.length == 1) {
      widget.onSelected(group.marks.single.id);
      return;
    }
    final onPlaceSelected = widget.onPlaceSelected;
    final point = group.marks.first.point;
    if (onPlaceSelected != null &&
        group.marks.every((mark) => mark.point == point)) {
      final here = group.marks.toSet();
      onPlaceSelected(widget.marks.where(here.contains).toList());
      return;
    }
    final controller = MapController.of(context);
    controller.fitCamera(
      CameraFit.coordinates(
        coordinates: [for (final mark in group.marks) mark.point],
        padding: const EdgeInsets.all(_largest * 1.5),
        maxZoom: camera.maxZoom,
      ),
    );
    // On a small screen, what fits can be what was already shown.
    if (controller.camera.zoom < camera.zoom + 1) {
      controller.move(point, camera.clampZoom(camera.zoom + 1));
    }
  }

  @override
  Widget build(BuildContext context) {
    final camera = MapCamera.of(context);
    final style = MapStyle.of(context);
    final screen = (Offset.zero & camera.size).inflate(_largest);
    return MarkerLayer(
      markers: [
        for (final group in _groupsOf(camera))
          if (screen.contains(
            camera.latLngToScreenOffset(group.marks.first.point),
          ))
            _marker(camera, style, group),
      ],
    );
  }

  Marker _marker(MapCamera camera, MapStyle style, MarkGroup group) {
    final selected = group.marks.any((mark) => mark.id == widget.selectedId);
    final (plain, line) = style.colorsOf(enabled: true, selected: selected);
    final colors = group.colors;
    final own = colors.length == 1 ? colors.single : null;
    final fill = selected ? plain : own ?? plain;
    // One colour cannot say that there are several subjects: a ring has them all.
    final ring = colors.length > 1
        ? [for (final color in colors) color ?? line]
        : const <Color>[];
    final ink = readableOn([fill], blackOrWhiteOn([fill]));
    final size = math.min(
      _largest,
      (group.icon == null ? 26 : 30) +
          6 * math.log(math.max(1, group.count)) / math.ln10,
    );
    return Marker(
      point: group.marks.first.point,
      width: size,
      height: size,
      child: Tooltip(
        message: group.label,
        excludeFromSemantics: true,
        child: Semantics(
          button: true,
          selected: selected,
          label: '${group.label}, ${group.count}',
          excludeSemantics: true,
          onTap: () => _choose(camera, group),
          child: MouseRegion(
            cursor: SystemMouseCursors.click,
            child: GestureDetector(
              onTap: () => _choose(camera, group),
              child: CustomPaint(
                foregroundPainter: ring.isEmpty ? null : _RingPainter(ring),
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: fill,
                    border: Border.all(
                      // On a colour of its own, the outline parts it from the marks around.
                      color: own != null && !selected ? ink : line,
                      width: style.borderWidth * (selected ? 2.5 : 1.5),
                    ),
                  ),
                  child: Center(
                    child: group.icon != null
                        ? Icon(group.icon, size: 18, color: ink)
                        : Text(
                            '${group.count}',
                            textScaler: TextScaler.noScaling,
                            style: TextStyle(
                              color: ink,
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// The colours of the subjects of a group, in equal parts of its outline.
class _RingPainter extends CustomPainter {
  const _RingPainter(this.colors);

  static const _width = 5.0;

  final List<Color> colors;

  @override
  void paint(Canvas canvas, Size size) {
    final bounds = (Offset.zero & size).deflate(_width / 2);
    final part = 2 * math.pi / colors.length;
    for (final (index, color) in colors.indexed) {
      canvas.drawArc(
        bounds,
        index * part - math.pi / 2,
        part,
        false,
        Paint()
          ..color = color
          ..style = PaintingStyle.stroke
          ..strokeWidth = _width,
      );
    }
  }

  @override
  bool shouldRepaint(_RingPainter old) => !listEquals(old.colors, colors);
}
