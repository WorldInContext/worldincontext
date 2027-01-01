import 'dart:math';

import 'package:flutter/widgets.dart';
import 'package:flutter_map/flutter_map.dart';

import 'feature.dart';

/// Draws territories, each made of one or several parts.
///
/// Every part costs about the same to draw, whatever its size, and a map of the world has
/// more than a thousand islands of one or two pixels. They are only drawn once zoomed in.
class TerritoryLayer extends StatefulWidget {
  const TerritoryLayer({
    super.key,
    required this.territories,
    required this.hitNotifier,
  });

  /// The parts of each territory. The first one has its name.
  final List<List<Polygon<MapFeature>>> territories;

  final LayerHitNotifier<MapFeature> hitNotifier;

  @override
  State<TerritoryLayer> createState() => _TerritoryLayerState();
}

class _TerritoryLayerState extends State<TerritoryLayer> {
  /// In pixels. A part is hidden when it is smaller in both directions.
  static const _smallest = 2;

  /// Each part, with the whole zoom from which it is drawn.
  late List<(Polygon<MapFeature>, int)> _parts;

  /// What is drawn at [_zoom]. The same widget is kept while the map moves: a new one would
  /// project every outline again.
  Widget? _layer;
  int? _zoom;

  @override
  void initState() {
    super.initState();
    _measure();
  }

  @override
  void didUpdateWidget(TerritoryLayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    _measure();
  }

  void _measure() {
    _layer = null;
    _parts = [];
    for (final territory in widget.territories) {
      final sizes = [for (final part in territory) _size(part.boundingBox)];
      final largest = sizes.fold(0.0, max);
      for (final (index, part) in territory.indexed) {
        // A territory is always there, and so is its name.
        final always = index == 0 || sizes[index] == largest;
        _parts.add((part, always ? 0 : _zoomFor(sizes[index])));
      }
    }
  }

  /// The larger side, as a share of the width of the world on the map.
  static double _size(LatLngBounds box) {
    final latitude = min(max(box.north.abs(), box.south.abs()), 85);
    // The map stretches what is far from the equator, in both directions.
    final height = (box.north - box.south) / cos(latitude * pi / 180);
    return max(box.east - box.west, height) / 360;
  }

  /// The first whole zoom where a part reaches [_smallest] before the next one.
  static int _zoomFor(double size) =>
      size <= 0 ? 0 : max(0, (log(_smallest / (256 * size)) / ln2).ceil() - 1);

  @override
  Widget build(BuildContext context) {
    final zoom = MapCamera.of(context).zoom.floor();
    if (_layer == null || zoom != _zoom) {
      _zoom = zoom;
      _layer = PolygonLayer<MapFeature>(
        hitNotifier: widget.hitNotifier,
        simplificationTolerance: 0.3,
        drawLabelsLast: true,
        polygons: [
          for (final (part, from) in _parts)
            if (from <= zoom) part,
        ],
      );
    }
    return _layer!;
  }
}
