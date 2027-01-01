import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'address.dart';
import 'json.dart';
import 'languages.dart';

/// Anything that has a name: a country, a city, a person, a law or a company.
class SearchApi {
  SearchApi(this._client);

  final ApiClient _client;

  /// A few of each kind, or many of a single [kind].
  Future<SearchResults> find(
    String text, {
    required DateTime day,
    String? perspective,
    String? kind,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'search'],
    query: {
      'text': text,
      'at': isoDay(day),
      'language': language.code,
      'perspective': ?perspective,
      'kind': ?kind,
    },
    decode: SearchResults.fromJson,
    cancellation: cancellation,
  );
}

class SearchResults {
  SearchResults.fromJson(Json json)
    : results = readList(json['results'], SearchResult.fromJson),
      kinds = [
        for (final one in readList(json['kinds'], (json) => json))
          (kind: one['kind']! as String, total: one['total']! as int),
      ];

  /// The best first.
  final List<SearchResult> results;

  /// With all that was found of each, even what is not in [results].
  final List<({String kind, int total})> kinds;
}

class SearchResult {
  SearchResult.fromJson(Json json)
    : kind = json['kind']! as String,
      key = json['key']! as String,
      name = json['name']! as String,
      detail = json['detail']! as String,
      firstDay = readDay(json['first_day']),
      lastDay = readDay(json['last_day']),
      day = readDay(json['day'])!,
      map = switch (json['map']) {
        null => null,
        final map => ResultMap.fromJson(map as Json),
      };

  /// `country`, `city`, `person` or another. The API can have some that are not known here.
  final String kind;

  /// What the other routes ask for.
  final String key;

  final String name;

  /// What tells it apart from others with the same name. Can be empty.
  final String detail;

  /// When it had this name, both included. Null without a limit.
  final DateTime? firstDay, lastDay;

  /// The closest to the day asked when it can be shown.
  final DateTime day;

  /// Where a territory is drawn on that [day]. Null if it is not.
  final ResultMap? map;
}

class ResultMap {
  ResultMap.fromJson(Json json)
    : perspective = json['perspective']! as String,
      entered = [
        for (final one in readList(json['entered'], (json) => json))
          (
            id: one['territory_id']! as String,
            perspective: one['perspective']! as String,
          ),
      ];

  final String perspective;

  /// From the whole map to the territory.
  final List<EnteredAddress> entered;
}
