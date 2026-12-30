import 'dart:ui';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import '../api.dart';

/// The routes of the Rust API about elections and referendums.
class ElectionsApi {
  ElectionsApi(this._client);

  final ApiClient _client;

  /// Every one that has results, the latest first.
  Future<Elections> all({Cancellation? cancellation}) => _client.get(
    ['v1', 'elections'],
    decode: Elections.fromJson,
    cancellation: cancellation,
  );

  /// Who came first in each territory of a map, by territory. Those without result are left out.
  Future<Map<String, Summary>> map(
    String election, {
    required DateTime day,
    required String perspective,
    String? within,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'elections', election, 'map'],
    query: {'at': isoDay(day), 'perspective': perspective, 'within': ?within},
    decode: (json) => {
      for (final one in json['territories']! as List<Object?>)
        (one! as Json)['territory_id']! as String: Summary.fromJson(
          one as Json,
        ),
    },
    cancellation: cancellation,
  );

  /// Fails with the code `result_not_found` for a territory without result.
  Future<ElectionResult> result(
    String election,
    String territoryId, {
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'elections', election, 'territories', territoryId],
    decode: ElectionResult.fromJson,
    cancellation: cancellation,
  );

  /// Those held in a territory until [day], the latest first.
  Future<List<PastResult>> of(
    String territoryId, {
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId, 'elections'],
    query: {'at': isoDay(day)},
    decode: (json) => _list(json['results'], PastResult.fromJson),
    cancellation: cancellation,
  );
}

class Elections {
  Elections.fromJson(Json json)
    : elections = _list(json['elections'], Election.fromJson),
      sources = _list(json['sources'], ElectionSource.fromJson);

  /// The latest first.
  final List<Election> elections;

  final List<ElectionSource> sources;

  ElectionSource? sourceOf(Election election) =>
      sources.where((one) => one.code == election.source).firstOrNull;
}

/// One round of an election, or a referendum.
class Election {
  Election.fromJson(Json json)
    : code = json['code']! as String,
      kind = json['kind']! as String,
      name = json['name']! as String,
      round = json['round'] as int?,
      question = json['question']! as String,
      heldOn = DateTime.parse('${json['held_on']! as String}T00:00:00Z'),
      territoryId = json['territory_id'] as String?,
      note = json['note']! as String,
      source = json['source']! as String;

  /// Such as `parliament` or `regional`.
  final String kind;

  final String code, name;

  /// Null if there is only one.
  final int? round;

  /// Empty for an election.
  final String question;

  final DateTime heldOn;

  /// The territory that voted.
  final String? territoryId;

  /// What a reader must know. Often empty.
  final String note;

  /// The code of an [ElectionSource].
  final String source;
}

class ElectionSource {
  ElectionSource.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      publisher = json['publisher']! as String,
      url = json['url']! as String,
      license = json['license']! as String,
      note = json['note']! as String;

  final String code, name, publisher, url, license, note;
}

/// Who voted in a place, and who came first there.
class Summary {
  Summary.fromJson(Json json)
    : registered = json['registered'] as int?,
      voters = json['voters'] as int?,
      expressed = json['expressed'] as int?,
      leading = _list(json['leading'], Votes.fromJson);

  /// Null if the source does not say, like the two others.
  final int? registered, voters, expressed;

  /// Several if they are tied.
  final List<Votes> leading;
}

/// What a candidate, a list, a party or an answer received.
class Votes {
  Votes.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      affiliation = json['affiliation'] as String?,
      color = _color(json['color']! as String),
      votes = json['votes']! as int;

  final String code, name;

  /// Null if there is none.
  final String? affiliation;

  /// Null if there is none.
  final Color? color;

  final int votes;
}

/// The whole result of an election in a territory.
class ElectionResult {
  ElectionResult.fromJson(Json json)
    : label = json['label']! as String,
      registered = json['registered'] as int?,
      voters = json['voters'] as int?,
      blank = json['blank'] as int?,
      spoiled = json['spoiled'] as int?,
      expressed = json['expressed'] as int?,
      votes = _list(json['votes'], Votes.fromJson);

  /// Name of the place in the source.
  final String label;

  /// Null if the source does not say.
  final int? registered, voters, blank, spoiled, expressed;

  /// The most voted for first.
  final List<Votes> votes;
}

/// An election in a territory, in short.
class PastResult {
  PastResult.fromJson(Json json)
    : election = json['election']! as String,
      name = json['name']! as String,
      round = json['round'] as int?,
      heldOn = DateTime.parse('${json['held_on']! as String}T00:00:00Z'),
      summary = Summary.fromJson(json);

  /// The code of an [Election].
  final String election;

  final String name;
  final int? round;
  final DateTime heldOn;
  final Summary summary;
}

List<T> _list<T>(Object? json, T Function(Json json) read) => [
  for (final one in json! as List<Object?>) read(one! as Json),
];

/// `#1F6FB2`. Null if it is empty.
Color? _color(String text) => text.isEmpty
    ? null
    : Color(0xFF000000 | int.parse(text.substring(1), radix: 16));
