import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

import '../api.dart';

/// What is built: roads, railways, ports, airports, power stations…
class InfrastructuresApi {
  InfrastructuresApi(this._client);

  final ApiClient _client;

  /// In the order to offer them.
  Future<List<InfrastructureKind>> kinds({Cancellation? cancellation}) =>
      _client.get(
        ['v1', 'infrastructure-kinds'],
        decode: (json) => _list(json['kinds'], InfrastructureKind.fromJson),
        cancellation: cancellation,
      );

  /// Those of [territoryId], or of the whole world.
  Future<Infrastructures> of(
    String kind, {
    required DateTime day,
    required String perspective,
    String? territoryId,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'infrastructures'],
    query: {
      'at': isoDay(day),
      'kind': kind,
      'perspective': perspective,
      'territory_id': ?territoryId,
      'limit': '10000',
    },
    decode: Infrastructures.fromJson,
    cancellation: cancellation,
  );

  /// What is counted in an infrastructure, by its [InfrastructurePoint.record]. Often nothing.
  Future<List<Traffic>> trafficOf(
    String record, {
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'infrastructures', record, 'figures'],
    query: {'at': isoDay(day)},
    decode: (json) => _list(json['indicators'], Traffic.fromJson),
    cancellation: cancellation,
  );
}

/// The passengers of an airport, or anything else that is counted there.
class Traffic {
  Traffic.fromJson(Json json)
    : indicator = Indicator.fromJson(json['indicator']! as Json),
      lastDay = switch (json['last_day']) {
        final String day => DateTime.parse('${day}T00:00:00Z'),
        _ => null,
      },
      figures = _list(json['figures'], Figure.fromJson),
      years = _list(json['years'], TrafficYear.fromJson);

  final Indicator indicator;

  /// The day of [figures], when they are all older than the day asked.
  final DateTime? lastDay;

  /// Those of the day. The parts of a total have dimensions.
  final List<Figure> figures;

  /// One total a year, the oldest first. Some years can be missing.
  final List<TrafficYear> years;
}

class TrafficYear {
  TrafficYear.fromJson(Json json)
    : year = json['year']! as int,
      value = json['value']! as String,
      source = json['source']! as String;

  final int year;

  /// The exact number.
  final String value;

  /// The code of who counted. Two of them can count in different ways.
  final String source;
}

class InfrastructureKind {
  InfrastructureKind.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      description = json['description']! as String,
      isLine = json['is_line']! as bool,
      unit = json['unit']! as String,
      categories = {
        for (final category in _list(json['categories'], (json) => json))
          category['code']! as String: category['name']! as String,
      };

  final String code, name, description;

  /// Whether they are lines, such as roads, rather than points.
  final bool isLine;

  /// Of the sizes. Empty if they have none.
  final String unit;

  /// The names by code, in the order to show them.
  final Map<String, String> categories;
}

class Infrastructures {
  Infrastructures.fromJson(Json json)
    : total = json['total']! as int,
      points = _list(json['points'], InfrastructurePoint.fromJson),
      lines = _list(json['lines'], InfrastructureLines.fromJson),
      sources = _list(json['sources'], InfrastructureSource.fromJson);

  /// More than [points] when the list was cut.
  final int total;

  /// The largest first.
  final List<InfrastructurePoint> points;

  final List<InfrastructureLines> lines;

  /// Some licences require to show them.
  final List<InfrastructureSource> sources;
}

class InfrastructurePoint {
  InfrastructurePoint.fromJson(Json json)
    : id = '${json['id']! as int}',
      record = json['record']! as String,
      category = json['category']! as String,
      code = json['code']! as String,
      name = json['name']! as String,
      place = json['place']! as String,
      owner = json['owner']! as String,
      size = json['size'] as String?,
      period = Period.fromJson(json['period']! as Json),
      seenOn = switch (json['seen_on']) {
        final String day => DateTime.parse('${day}T00:00:00Z'),
        _ => null,
      },
      evidence = json['evidence']! as String,
      source = json['source']! as String,
      point = LatLng(
        (json['latitude']! as num).toDouble(),
        (json['longitude']! as num).toDouble(),
      );

  final String id;

  /// The same after a correction of its source.
  final String record;

  /// Codes of a category of its kind, and of its source.
  final String category, source;

  /// Empty when it is not known.
  final String code, name, place, owner, evidence;

  /// Exact, in the unit of its kind. Null if it is not known.
  final String? size;

  final Period period;

  /// A day on which the source says that it was there.
  final DateTime? seenOn;

  final LatLng point;
}

/// All the lines of a category that come from one source.
class InfrastructureLines {
  InfrastructureLines.fromJson(Json json)
    : category = json['category']! as String,
      certain = json['certainly_valid']! as bool,
      shape = GeoShape.fromGeoJson(json['shape']! as Json);

  final String category;

  /// False when nobody knows if they were still there on that day.
  final bool certain;

  final GeoShape shape;
}

class InfrastructureSource extends Source {
  InfrastructureSource.fromJson(super.json)
    : code = json['code']! as String,
      note = json['note']! as String,
      firstDay = switch (json['first_day']) {
        final String day => DateTime.parse('${day}T00:00:00Z'),
        _ => null,
      },
      super.fromJson();

  final String code;

  /// What a reader must know. Can be empty.
  final String note;

  /// Before it, there is nothing to show.
  final DateTime? firstDay;
}

List<T> _list<T>(Object? json, T Function(Json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];
