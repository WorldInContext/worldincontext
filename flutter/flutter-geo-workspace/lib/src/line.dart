import 'package:flutter/foundation.dart';
import 'package:flutter/painting.dart';

import 'feature.dart';

/// Lines drawn over the features, such as roads. What is under them can still be chosen.
@immutable
class MapLine {
  const MapLine({
    required this.shape,
    required this.color,
    this.width = 1.5,
    this.uncertain = false,
  });

  /// Only its lines are drawn.
  final GeoShape shape;

  final Color color;

  /// In pixels, whatever the zoom.
  final double width;

  /// Drawn with dashes, when they are only possible.
  final bool uncertain;
}
