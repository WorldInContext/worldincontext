import 'package:flutter/foundation.dart';
import 'package:flutter/painting.dart';
import 'package:latlong2/latlong.dart';

/// An outline and its holes.
typedef PolygonRings = ({List<LatLng> outline, List<List<LatLng>> holes});

/// The areas, lines and points of a GeoJSON geometry.
@immutable
class GeoShape {
  const GeoShape({
    this.polygons = const [],
    this.lines = const [],
    this.points = const [],
  });

  /// Reads any GeoJSON geometry.
  ///
  /// Throws a [FormatException] for anything else.
  factory GeoShape.fromGeoJson(Map<String, Object?> json) {
    try {
      final coordinates = json['coordinates'] as List<Object?>? ?? const [];
      switch (json['type']) {
        case 'Point':
          return GeoShape(points: [_position(coordinates)]);
        case 'MultiPoint':
          return GeoShape(points: _positions(coordinates));
        case 'LineString':
          return GeoShape(lines: [_positions(coordinates)]);
        case 'MultiLineString':
          return GeoShape(
            lines: [
              for (final line in coordinates)
                _positions(line! as List<Object?>),
            ],
          );
        case 'Polygon':
          return GeoShape(polygons: [?_polygon(coordinates)]);
        case 'MultiPolygon':
          return GeoShape(
            polygons: [
              for (final polygon in coordinates)
                ?_polygon(polygon! as List<Object?>),
            ],
          );
        case 'GeometryCollection':
          final shapes = [
            for (final geometry in json['geometries']! as List<Object?>)
              GeoShape.fromGeoJson(geometry! as Map<String, Object?>),
          ];
          return GeoShape(
            polygons: [for (final shape in shapes) ...shape.polygons],
            lines: [for (final shape in shapes) ...shape.lines],
            points: [for (final shape in shapes) ...shape.points],
          );
        case final type:
          throw FormatException('Unsupported geometry: $type');
      }
    } on TypeError catch (error) {
      throw FormatException('Not a GeoJSON geometry: $error');
    }
  }

  final List<PolygonRings> polygons;
  final List<List<LatLng>> lines;
  final List<LatLng> points;

  /// Every position of the outlines, lines and points.
  Iterable<LatLng> get positions => polygons
      .expand((polygon) => polygon.outline)
      .followedBy(lines.expand((line) => line))
      .followedBy(points);

  static LatLng _position(List<Object?> position) {
    if (position case [final num longitude, final num latitude, ...]) {
      return LatLng(latitude.toDouble(), longitude.toDouble());
    }
    throw const FormatException('Not a position');
  }

  static List<LatLng> _positions(List<Object?> positions) => [
    for (final position in positions) _position(position! as List<Object?>),
  ];

  static PolygonRings? _polygon(List<Object?> rings) => rings.isEmpty
      ? null
      : (
          outline: _positions(rings.first! as List<Object?>),
          holes: [
            for (final ring in rings.skip(1))
              _positions(ring! as List<Object?>),
          ],
        );
}

/// Something on the map.
@immutable
class MapFeature {
  const MapFeature({
    required this.id,
    required this.label,
    required this.shape,
    this.enabled = false,
    this.uncertain = false,
    this.color,
  });

  /// Given back when the user chooses it. Several features can share it.
  final String id;

  final String label;

  /// Its lines are not drawn: see `MapLine`.
  final GeoShape shape;

  /// Whether it can be opened. The application decides, usually from its backend.
  final bool enabled;

  /// Drawn with dashes, when the shape is only possible.
  final bool uncertain;

  /// Fills it, to compare figures. Null for the colour of the theme, that says if it opens.
  final Color? color;
}
