import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

/// The Rust API of the product: `contracts/worldincontext/v1/openapi.json`.
class WorldApi {
  WorldApi(this._client);

  final ApiClient _client;

  /// The viewpoints that borders can be drawn from.
  Future<List<Perspective>> perspectives() => _client.get([
    'v1',
    'queries',
    'perspectives',
  ], decode: (json) => _list(json['rows'], Perspective.fromJson));

  Future<WorldMap> map({
    required DateTime day,
    required String perspective,
    required String domain,
    required String language,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'map'],
    query: {
      'at': isoDay(day),
      'perspective': perspective,
      'domain': domain,
      'language': language,
    },
    decode: WorldMap.fromJson,
    cancellation: cancellation,
  );

  /// Fails with the code `profile_unavailable` if it cannot be opened that day.
  Future<Profile> profile(
    String territoryId, {
    required DateTime day,
    required String domain,
    required String language,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId],
    query: {'at': isoDay(day), 'domain': domain, 'language': language},
    decode: Profile.fromJson,
    cancellation: cancellation,
  );
}

typedef Json = Map<String, Object?>;

String isoDay(DateTime day) => day.toIso8601String().substring(0, 10);

List<T> _list<T>(Object? json, T Function(Json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];

List<String> _strings(Object? json) => (json! as List<Object?>).cast<String>();

DateTime? _day(Object? json) => switch (json) {
  null => null,
  final String day => DateTime.parse('${day}T00:00:00Z'),
  _ => throw FormatException('Not a day: $json'),
};

class Perspective {
  const Perspective({
    required this.key,
    required this.name,
    required this.description,
  });

  Perspective.fromJson(Json json)
    : key = json['key']! as String,
      name = json['name']! as String,
      description = json['description']! as String;

  final String key, name, description;
}

class WorldMap {
  WorldMap.fromJson(Json json)
    : perspective = Perspective.fromJson(
        (json['context']! as Json)['perspective']! as Json,
      ),
      territories = _list(json['features'], Territory.fromJson);

  final Perspective perspective;

  /// A territory appears twice when the date of a border change is uncertain.
  final List<Territory> territories;
}

class Territory {
  Territory.fromJson(Json json)
    : this._(json['properties']! as Json, json['geometry']! as Json);

  Territory._(Json properties, Json geometry)
    : id = properties['territory_id']! as String,
      names = _strings(properties['names']),
      certain = properties['certainly_valid']! as bool,
      coverage = Coverage.fromJson(properties['coverage']! as Json),
      shape = GeoShape.fromGeoJson(geometry);

  final String id;

  /// Several when the date of a change is uncertain; none if not known in this language.
  final List<String> names;

  /// False if this shape is only possible on that day.
  final bool certain;

  final Coverage coverage;
  final GeoShape shape;
}

class Coverage {
  Coverage.fromJson(Json json)
    : status = json['status']! as String,
      capabilities = _strings(json['capabilities']);

  /// Only describes the data. What can be done is in [capabilities].
  final String status;

  final List<String> capabilities;

  bool get canOpen => capabilities.contains('open_profile');
}

class Profile {
  Profile.fromJson(Json json)
    : names = _strings(json['names']),
      figures = _list(json['figures'], Figure.fromJson);

  final List<String> names;

  /// One per series: never add or average them.
  final List<Figure> figures;
}

class Figure {
  Figure.fromJson(Json json)
    : indicator = json['indicator']! as String,
      value = json['value'] as String?,
      status = json['status']! as String,
      unit = json['unit']! as String,
      population = json['population']! as String,
      dimensions = json['dimensions']! as Json,
      period = Period.fromJson(json['period']! as Json),
      publishedOn = _day(json['published_on']),
      method = switch (json['method']) {
        null => null,
        final method => '${(method as Json)['code']} ${method['version']}',
      },
      source = Source.fromJson(json['source']! as Json);

  final String indicator;

  /// The exact number, never rounded. Null if there is none: [status] says why.
  final String? value;

  final String status, unit;

  /// Who is counted. Empty if the source does not say.
  final String population;

  final Map<String, Object?> dimensions;
  final Period period;
  final DateTime? publishedOn;
  final String? method;
  final Source source;
}

class Period {
  Period.fromJson(Json json)
    : from = Bound.fromJson(json['from']! as Json),
      to = Bound.fromJson(json['to']! as Json),
      certain = json['certainly_valid']! as bool;

  /// [from] is included, [to] is not.
  final Bound from, to;

  /// False if the figure is only possibly valid on the day asked.
  final bool certain;
}

class Bound {
  Bound.fromJson(Json json)
    : earliest = _day(json['earliest']),
      latest = _day(json['latest']),
      precision = json['precision']! as String;

  final DateTime? earliest, latest;
  final String precision;
}

class Source {
  Source.fromJson(Json json)
    : name = json['name']! as String,
      publisher = json['publisher']! as String,
      url = json['url']! as String,
      license = json['license']! as String;

  /// Empty when it is not known.
  final String name, publisher, url, license;
}
