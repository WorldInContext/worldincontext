import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

import '../api.dart';
import '../json.dart';
import '../languages.dart';

/// What is built: roads, railways, ports, airports, power stations…
class InfrastructuresApi {
  InfrastructuresApi(this._client);

  final ApiClient _client;

  /// In the order to offer them.
  Future<List<InfrastructureKind>> kinds({Cancellation? cancellation}) =>
      _client.get(
        ['v1', 'infrastructure-kinds'],
        decode: (json) => readList(json['kinds'], InfrastructureKind.fromJson),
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
    decode: (json) => readList(json['indicators'], Traffic.fromJson),
    cancellation: cancellation,
  );
}

/// The passengers of an airport, or anything else that is counted there.
class Traffic {
  Traffic.fromJson(Json json)
    : indicator = Indicator.fromJson(json['indicator']! as Json),
      lastDay = readDay(json['last_day']),
      figures = readList(json['figures'], Figure.fromJson),
      years = readList(json['years'], TrafficYear.fromJson);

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
      _name = json['name']! as String,
      _description = json['description']! as String,
      isLine = json['is_line']! as bool,
      _unit = json['unit']! as String,
      _categories = {
        for (final category in readList(json['categories'], (json) => json))
          category['code']! as String: category['name']! as String,
      };

  final String code;
  final String _description;
  String get description => named(_description);
  final String _name;
  String get name => named(_name);

  /// Whether they are lines, such as roads, rather than points.
  final bool isLine;

  /// Of the sizes. Empty if they have none.
  final String _unit;
  String get unit => named(_unit);

  /// The names by code, in the order to show them.
  Map<String, String> get categories => {
    for (final MapEntry(:key, :value) in _categories.entries) key: named(value),
  };
  final Map<String, String> _categories;
}

class Infrastructures {
  Infrastructures.fromJson(Json json)
    : total = json['total']! as int,
      points = readList(json['points'], InfrastructurePoint.fromJson),
      lines = readList(json['lines'], InfrastructureLines.fromJson),
      sources = readList(json['sources'], Source.fromJson);

  /// More than [points] when the list was cut.
  final int total;

  /// The largest first.
  final List<InfrastructurePoint> points;

  final List<InfrastructureLines> lines;

  /// Some licences require to show them.
  final List<Source> sources;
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
      seenOn = readDay(json['seen_on']),
      evidence = json['evidence']! as String,
      source = json['source']! as String,
      linksKey = json['links_key']! as String,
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

  /// Who owns or runs it is asked with this. Empty if nobody can say.
  final String linksKey;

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
