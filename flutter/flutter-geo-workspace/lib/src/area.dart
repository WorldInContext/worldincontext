import 'package:flutter/foundation.dart';
import 'package:flutter/painting.dart';

import 'feature.dart';

/// Land drawn over the features, which can still be chosen under it.
@immutable
class MapArea {
  const MapArea({required this.shape, required this.color});

  /// Only its polygons are drawn.
  final GeoShape shape;

  /// Translucent, so that what is under it can be read.
  final Color color;
}
