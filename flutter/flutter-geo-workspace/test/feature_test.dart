import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const ring = [
    [0, 0],
    [4, 0],
    [4, 4],
    [0, 0],
  ];

  test('reads longitude before latitude, and holes', () {
    final shape = GeoShape.fromGeoJson(const {
      'type': 'Polygon',
      'coordinates': [
        [
          [2.5, 51.1],
          [8, 49.5, 120],
          [2.5, 51.1],
        ],
        ring,
      ],
    });
    final polygon = shape.polygons.single;
    expect(polygon.outline.first.longitude, 2.5);
    expect(polygon.outline.first.latitude, 51.1);
    expect(polygon.holes.single, hasLength(4));
  });

  test('reads several shapes', () {
    final shape = GeoShape.fromGeoJson(const {
      'type': 'GeometryCollection',
      'geometries': [
        {
          'type': 'MultiPolygon',
          'coordinates': [
            [ring],
            [ring],
          ],
        },
        {
          'type': 'Point',
          'coordinates': [1, 2],
        },
        {'type': 'Polygon', 'coordinates': <Object>[]},
        {
          'type': 'MultiLineString',
          'coordinates': [ring, ring],
        },
      ],
    });
    expect(shape.polygons, hasLength(2));
    expect(shape.points, hasLength(1));
    expect(shape.lines, hasLength(2));
    expect(shape.positions, hasLength(17));
  });

  test('refuses what it cannot draw', () {
    for (final json in const [
      {'type': 'Circle', 'coordinates': ring},
      {
        'type': 'LineString',
        'coordinates': [1, 2],
      },
      {'type': 'Polygon', 'coordinates': 3},
      {
        'type': 'Point',
        'coordinates': ['a', 'b'],
      },
      {'type': 'GeometryCollection'},
    ]) {
      expect(() => GeoShape.fromGeoJson(json), throwsFormatException);
    }
  });
}
