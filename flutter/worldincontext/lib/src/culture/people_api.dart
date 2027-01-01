import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

import '../api.dart';
import '../json.dart';
import '../languages.dart';

/// Which place of a life puts someone on the map.
enum LifePlace {
  life,
  birth;

  String get label => switch (this) {
    life => texts.placeLived,
    birth => texts.placeBorn,
  };
}

/// Which people are given.
enum Lives {
  day,
  all;

  String get label => switch (this) {
    day => texts.livesDay,
    all => texts.livesAll,
  };
}

/// The known people: scientists, artists, writers…
class PeopleApi {
  PeopleApi(this._client);

  final ApiClient _client;

  /// [domain] is the code of a domain.
  Future<KnownPeople> people({
    required DateTime day,
    required String domain,
    required String perspective,
    required LifePlace place,
    required Lives lives,
    String? territoryId,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'biographies'],
    query: {
      'at': isoDay(day),
      'domain': domain,
      'perspective': perspective,
      'place': place.name,
      'period': lives.name,
      'territory_id': ?territoryId,
      'limit': '5000',
    },
    decode: KnownPeople.fromJson,
    cancellation: cancellation,
  );

  Future<PersonDetail> person(String code, {Cancellation? cancellation}) =>
      _client.get(
        ['v1', 'biographies', code],
        decode: PersonDetail.fromJson,
        cancellation: cancellation,
      );

  /// The same, for a code that may be unknown. Null if it is.
  Future<PersonDetail?> find(String code) async {
    try {
      return await person(code);
    } on ApiErrorResponse catch (error) {
      if (error.code == 'unknown_person') return null;
      rethrow;
    }
  }
}

class KnownPeople {
  KnownPeople.fromJson(Json json)
    : _description = (json['domains']! as List<Object?>)
          .cast<Json>()
          .where((domain) => domain['code'] == json['domain'])
          .map((domain) => domain['description']! as String)
          .firstOrNull,
      total = json['total']! as int,
      people = readList(json['people'], Personality.fromJson),
      sources = readList(json['sources'], Source.fromJson);

  /// Of the domain. Null if there is none.
  final String? _description;
  String? get description => switch (_description) {
    final text? => named(text),
    null => null,
  };

  /// It can be more than [people].
  final int total;

  /// The best known first.
  final List<Personality> people;

  final List<Source> sources;
}

class Personality {
  Personality.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      description = json['description']! as String,
      born = json['born']! as String,
      died = json['died']! as String,
      placeKind = json['place_kind']! as String,
      location = json['location']! as String,
      point = readPoint(json['point']),
      certain = json['certainly_valid']! as bool;

  final String code, name;

  /// Empty if it is not known.
  final String description;

  /// In words. Empty if they are not known.
  final String born, died;

  /// What happened at [point], such as `birth` or `work`. Empty if no place is known.
  final String placeKind;

  /// By its name of today. Empty if it is not known.
  final String location;

  /// Null if there is nothing to draw.
  final LatLng? point;

  /// False if it is only possibly alive that day.
  final bool certain;
}

class PersonDetail {
  PersonDetail.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      born = json['born']! as String,
      died = json['died']! as String,
      url = json['url']! as String,
      notes = readList(json['notes'], PersonNote.fromJson),
      steps = readList(json['steps'], LifeStep.fromJson),
      creations = readList(json['creations'], PersonCreation.fromJson),
      sources = readList(json['sources'], Source.fromJson);

  /// Its Wikidata item.
  final String code;

  final String name;
  final String born, died;

  /// Its page in the source, or empty.
  final String url;

  /// What the other sources say, the one to trust first first.
  final List<PersonNote> notes;

  /// In the order of their start. Those that nobody dates come last.
  final List<LifeStep> steps;

  /// In the order of their dates. Those that nobody dates come last.
  final List<PersonCreation> creations;

  final List<Source> sources;
}

/// What a source says of someone in a few words.
class PersonNote {
  PersonNote.fromJson(Json json)
    : text = json['text']! as String,
      url = json['url']! as String,
      source = json['source']! as String;

  /// [url] is its page in the source, or empty, and [source] the code of it.
  final String text, url, source;
}

/// A discovery or a work of someone.
class PersonCreation {
  PersonCreation.fromJson(Json json)
    : name = json['name']! as String,
      description = json['description']! as String,
      domain = json['domain']! as String,
      made = json['made']! as String,
      url = json['url']! as String;

  /// [domain] is the code of a domain. The rest is empty if it is not known.
  final String name, description, domain, made, url;
}

class LifeStep {
  LifeStep.fromJson(Json json)
    : kind = json['kind']! as String,
      title = json['title']! as String,
      detail = json['detail']! as String,
      location = json['location']! as String,
      point = readPoint(json['point']),
      from = Bound.fromJson((json['period']! as Json)['from']! as Json),
      to = Bound.fromJson((json['period']! as Json)['to']! as Json);

  /// `birth`, `study`, `work`, `residence`, `award` or `death`.
  final String kind;

  /// Empty if only the place is known.
  final String title;

  /// Such as a diploma. Often empty.
  final String detail;

  final String location;
  final LatLng? point;

  /// Both can be unknown. An unknown end does not mean that it still goes on.
  final Bound from, to;

  bool get isDated => from.earliest != null || to.latest != null;
}
