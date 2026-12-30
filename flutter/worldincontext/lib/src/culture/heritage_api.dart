import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

import '../api.dart';

/// The world heritage and the monuments.
class HeritageApi {
  HeritageApi(this._client);

  final ApiClient _client;

  /// The sites of a day. [kind] is the code of a kind.
  Future<HeritageSites> sites({
    required DateTime day,
    required String kind,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'heritage'],
    query: {'at': isoDay(day), 'kind': kind},
    decode: HeritageSites.fromJson,
    cancellation: cancellation,
  );

  Future<SiteDetail> site(
    int id, {
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'heritage', '$id'],
    query: {'at': isoDay(day)},
    decode: SiteDetail.fromJson,
    cancellation: cancellation,
  );
}

class HeritageSites {
  HeritageSites.fromJson(Json json)
    : kind = json['kind']! as String,
      kinds = _list(json['kinds'], HeritageKind.fromJson),
      sites = _list(json['sites'], HeritageSite.fromJson),
      sources = _list(json['sources'], EventSource.fromJson);

  /// The code of the one that is given. Empty if there is none.
  final String kind;

  /// In the order to show them.
  final List<HeritageKind> kinds;

  /// The best known first.
  final List<HeritageSite> sites;

  final List<EventSource> sources;
}

class HeritageKind {
  HeritageKind.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      description = json['description']! as String,
      firstDay = switch (json['first_day']) {
        final String day => DateTime.parse('${day}T00:00:00Z'),
        _ => null,
      };

  final String code, name, description;

  /// Null if some sites were always there.
  final DateTime? firstDay;
}

class HeritageSite {
  HeritageSite.fromJson(Json json)
    : id = json['id']! as int,
      name = json['name']! as String,
      nature = json['nature']! as String,
      location = json['location']! as String,
      point = switch (json['point']) {
        [final num longitude, final num latitude] => LatLng(
          latitude.toDouble(),
          longitude.toDouble(),
        ),
        _ => null,
      },
      certain = json['certainly_valid']! as bool;

  final int id;
  final String name;

  /// Empty if they are not known. The place is the one of today.
  final String nature, location;

  /// Null if there is nothing to draw.
  final LatLng? point;

  /// False if it is only possibly there that day.
  final bool certain;
}

class SiteDetail {
  SiteDetail.fromJson(Json json)
    : startsWhenBuilt = json['starts_when'] == 'built',
      built = json['built']! as String,
      protections = [
        for (final one in (json['protections']! as List<Object?>).cast<Json>())
          (name: one['name']! as String, since: one['since']! as String),
      ],
      period = Period.fromJson(json['period']! as Json),
      url = json['url']! as String;

  /// Otherwise, [period] starts with its protection: it was already there before.
  final bool startsWhenBuilt;

  /// In words. Empty if it is not known.
  final String built;

  /// Since when is in words, or empty.
  final List<({String name, String since})> protections;

  final Period period;

  /// Its page in the source, or empty.
  final String url;
}

List<T> _list<T>(Object? json, T Function(Json json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];
