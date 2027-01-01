import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

import '../api.dart';
import '../json.dart';
import '../languages.dart';

/// When the creations that are given were made.
enum Made {
  past,
  decade,
  all;

  String get label => switch (this) {
    past => texts.madePast,
    decade => texts.madeDecade,
    all => texts.livesAll,
  };
}

/// The known discoveries and works, with their authors.
class CreationsApi {
  CreationsApi(this._client);

  final ApiClient _client;

  /// [domain] is the code of a domain of people.
  Future<KnownCreations> creations({
    required DateTime day,
    required String domain,
    required String perspective,
    required Made made,
    String? territoryId,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'creations'],
    query: {
      'at': isoDay(day),
      'domain': domain,
      'perspective': perspective,
      'period': made.name,
      'territory_id': ?territoryId,
      'limit': '5000',
    },
    decode: KnownCreations.fromJson,
    cancellation: cancellation,
  );

  /// Null if nobody describes it.
  Future<ToldCreation?> find(String code) async {
    try {
      return await _client.get([
        'v1',
        'creations',
        code,
      ], decode: ToldCreation.fromJson);
    } on ApiErrorResponse catch (error) {
      if (error.code == 'unknown_creation') return null;
      rethrow;
    }
  }
}

/// A single creation, and who describes it.
class ToldCreation {
  ToldCreation.fromJson(Json json)
    : creation = Creation.fromJson({
        ...json['creation']! as Json,
        // It depends on a day, and there is none here.
        'certainly_valid': true,
        // The only one of [sources].
        'source': '',
      }),
      sources = readList(json['sources'], Source.fromJson);

  final Creation creation;
  final List<Source> sources;
}

class KnownCreations {
  KnownCreations.fromJson(Json json)
    : total = json['total']! as int,
      creations = readList(json['creations'], Creation.fromJson),
      sources = readList(json['sources'], Source.fromJson);

  /// It can be more than [creations].
  final int total;

  /// The best known first.
  final List<Creation> creations;

  final List<Source> sources;
}

class Creation {
  Creation.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      description = json['description']! as String,
      authors = readList(json['authors'], Author.fromJson),
      movement = json['movement']! as String,
      made = json['made']! as String,
      placeKind = json['place_kind']! as String,
      location = json['location']! as String,
      point = readPoint(json['point']),
      url = json['url']! as String,
      source = json['source']! as String,
      certain = json['certainly_valid']! as bool;

  final String code, name;

  /// Empty if it is not known.
  final String description;

  final List<Author> authors;

  /// Empty if it is not known.
  final String movement;

  /// When, in words. Empty if it is not known.
  final String made;

  /// What is at [point]: `made`, `site`, `kept` or `country`. Empty if no place is known.
  final String placeKind;

  /// By its name of today. Empty if it is not known.
  final String location;

  /// Null if there is nothing to draw.
  final LatLng? point;

  /// Its page in the source, or empty.
  final String url;

  /// Code of the source that describes it.
  final String source;

  /// False if it was only possibly made that day.
  final bool certain;
}

class Author {
  Author.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String;

  final String code, name;
}
