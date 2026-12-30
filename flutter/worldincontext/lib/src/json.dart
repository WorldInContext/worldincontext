import 'dart:ui';

import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

/// What the answers of the API are read with.
typedef Json = Map<String, Object?>;

String isoDay(DateTime day) => day.toIso8601String().substring(0, 10);

DateTime? readDay(Object? json) =>
    json == null ? null : DateTime.parse('${json as String}T00:00:00Z');

List<T> readList<T>(Object? json, T Function(Json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];

List<String> readStrings(Object? json) =>
    (json! as List<Object?>).cast<String>();

LatLng? readPoint(Object? json) => switch (json) {
  [final num longitude, final num latitude] => LatLng(
    latitude.toDouble(),
    longitude.toDouble(),
  ),
  _ => null,
};

/// `#rrggbb`, or null for anything else.
Color? readColor(Object? json) =>
    json is String && RegExp(r'^#[0-9a-fA-F]{6}$').hasMatch(json)
    ? Color(0xFF000000 | int.parse(json.substring(1), radix: 16))
    : null;
