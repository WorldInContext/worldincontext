import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';

/// What is known of each country, topic by topic, and how recent it is.
class ProgressApi {
  ProgressApi(this._client);

  final ApiClient _client;

  Future<Progress> all({
    required String perspective,
    required String language,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'progress'],
    query: {'perspective': perspective, 'language': language},
    decode: Progress.fromJson,
    cancellation: cancellation,
  );

  /// By code of topic. A topic that is not there has no data for this country.
  Future<Map<String, KnownTopic>> of(
    String territoryId, {
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId, 'progress'],
    decode: (json) => {
      for (final topic in _list(json['topics'], KnownTopic.fromJson))
        topic.code: topic,
    },
    cancellation: cancellation,
  );
}

class Progress {
  Progress.fromJson(Json json)
    : at = _day(json['at'])!,
      topics = _list(json['topics'], ProgressTopic.fromJson),
      sources = {
        for (final source in _list(json['sources'], ProgressSource.fromJson))
          source.code: source,
      },
      countries = _list(json['countries'], ProgressCountry.fromJson);

  final DateTime at;

  /// In the order to show them.
  final List<ProgressTopic> topics;

  final Map<String, ProgressSource> sources;
  final List<ProgressCountry> countries;

  /// By name, in the order of their first topic.
  late final Map<String, List<ProgressTopic>> sectors = () {
    final sectors = <String, List<ProgressTopic>>{};
    for (final topic in topics) {
      sectors.putIfAbsent(topic.sector, () => []).add(topic);
    }
    return sectors;
  }();

  /// How many topics every country should have.
  late final int expected = topics.where((topic) => topic.isExpected).length;

  /// Of the topics of all the countries.
  late final Share share = Share.sum([
    for (final topic in topics)
      if (topic.isExpected) shareOf(topic),
  ]);

  /// Of the countries, for a topic.
  Share shareOf(ProgressTopic topic) => Share(
    recent: topic.recent,
    known: topic.countries,
    total: countries.length,
  );

  ProgressCountry? country(String? id) =>
      countries.where((country) => country.id == id).firstOrNull;
}

/// A part of a whole: what is known, and what is recent among it.
class Share {
  const Share({required this.recent, required this.known, required this.total});

  Share.sum(Iterable<Share> shares)
    : recent = shares.fold(0, (sum, share) => sum + share.recent),
      known = shares.fold(0, (sum, share) => sum + share.known),
      total = shares.fold(0, (sum, share) => sum + share.total);

  final int recent, known, total;

  int get old => known - recent;
  int get missing => total - known;

  /// Rounded down: 100 only when nothing is missing.
  int get percent => total == 0 ? 0 : known * 100 ~/ total;
}

class ProgressTopic {
  ProgressTopic.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      sector = json['sector']! as String,
      isExpected = json['is_expected']! as bool,
      recentDays = json['recent_days'] as int?,
      countries = json['countries']! as int,
      recent = json['recent']! as int,
      lastDay = _day(json['last_day']),
      sources = (json['sources']! as List<Object?>).cast<String>();

  final String code, name, sector;

  /// False for what many countries never have, such as volcanoes.
  final bool isExpected;

  /// Null if the data never gets old.
  final int? recentDays;

  /// Those with some data, and those whose data is recent.
  final int countries, recent;

  /// Null if the data has no end, or if there is none.
  final DateTime? lastDay;

  final List<String> sources;
}

class ProgressSource {
  ProgressSource.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      publisher = json['publisher']! as String,
      url = json['url']! as String,
      license = json['license']! as String,
      readAt = switch (json['read_at']) {
        final String instant => DateTime.parse(instant).toLocal(),
        _ => null,
      },
      refreshDays = json['refresh_days'] as int?,
      isLate = json['is_late']! as bool;

  final String code, name, publisher, url, license;

  /// The last time that it was read with success.
  final DateTime? readAt;

  /// Null for a fixed edition.
  final int? refreshDays;

  final bool isLate;
}

class ProgressCountry {
  ProgressCountry.fromJson(Json json)
    : id = json['territory_id']! as String,
      names = Names.fromJson(json),
      known = json['known']! as int,
      recent = json['recent']! as int;

  final String id;
  final Names names;

  /// Among the topics that every country should have.
  final int known, recent;
}

class KnownTopic {
  KnownTopic.fromJson(Json json)
    : code = json['code']! as String,
      isRecent = json['is_recent']! as bool,
      firstDay = _day(json['first_day']),
      lastDay = _day(json['last_day']),
      levels = _list(
        json['levels'],
        (level) =>
            (level: level['level']! as String, items: level['items'] as int?),
      ),
      sources = (json['sources']! as List<Object?>).cast<String>();

  final String code;
  final bool isRecent;

  /// Null if there is no limit, or no date.
  final DateTime? firstDay, lastDay;

  /// The country first, then its parts. See the contract for what is counted.
  final List<({String level, int? items})> levels;

  final List<String> sources;
}

List<T> _list<T>(Object? json, T Function(Json json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];

DateTime? _day(Object? json) => switch (json) {
  final String day => DateTime.parse('${day}T00:00:00Z'),
  _ => null,
};
