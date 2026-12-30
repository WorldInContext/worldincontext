import 'package:flutter/foundation.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'config.dart';

/// What ties the countries together: alliances, sanctions, trade, aid, migration. And who owns the media.
class LinksApi {
  LinksApi(this._client);

  final ApiClient _client;

  /// Those of a territory, an organization, a media or a person. Without any group if none is known.
  Future<Links> of(
    Party party, {
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'links', party.kind, party.key],
    query: {'at': isoDay(day), 'language': language},
    decode: Links.fromJson,
    cancellation: cancellation,
  );
}

class Links {
  Links.fromJson(Json json)
    : groups = _list(json['groups'], LinkGroup.fromJson),
      sources = {
        for (final source in _list(json['sources'], LinkSource.fromJson))
          source.code: source,
      };

  /// In the order to show them.
  final List<LinkGroup> groups;

  /// By code.
  final Map<String, LinkSource> sources;
}

/// Links of one kind, in one direction, from one source.
class LinkGroup {
  LinkGroup.fromJson(Json json)
    : kind = json['kind']! as String,
      theme = json['theme']! as String,
      name = json['name']! as String,
      description = json['description']! as String,
      isOrigin = json['is_origin']! as bool,
      source = json['source']! as String,
      unit = json['unit']! as String,
      period = _period(json['period']),
      total = json['total'] as int?,
      links = _list(json['links'], Link.fromJson);

  final String kind, theme, name, description;
  final bool isOrigin;

  /// Code of the source.
  final String source;

  /// Empty for links without a value.
  final String unit;

  /// Of the values. Null without them.
  final Period? period;

  final int? total;
  final List<Link> links;

  /// The same from one day to another.
  Object get id => (kind, isOrigin, source);
}

class Link {
  Link.fromJson(Json json)
    : partner = Party.fromJson(json['partner']! as Json),
      title = json['title']! as String,
      value = json['value'] as int?,
      period = _period(json['period']),
      evidence = json['evidence']! as String;

  final Party partner;

  /// In the words of the source. Often empty.
  final String title;

  final int? value;

  /// How long it lasts. Null with a value: see the one of the group.
  final Period? period;

  final String evidence;
}

/// A territory, an organization, a media, or a person who owns some.
@immutable
class Party {
  const Party({required this.kind, required this.key, this.name = ''});

  const Party.territory(this.key) : kind = 'territory', name = '';

  Party.fromJson(Json json)
    : this(
        kind: json['kind']! as String,
        key: json['key']! as String,
        name: json['name']! as String,
      );

  final String kind, key, name;

  bool get isTerritory => kind == 'territory';

  @override
  bool operator ==(Object other) =>
      other is Party && other.kind == kind && other.key == key;

  @override
  int get hashCode => Object.hash(kind, key);
}

class LinkSource {
  LinkSource.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      publisher = json['publisher']! as String,
      url = json['url']! as String,
      license = json['license']! as String,
      note = json['note']! as String;

  final String code, name, publisher, url, license, note;
}

Period? _period(Object? json) =>
    json == null ? null : Period.fromJson(json as Json);

List<T> _list<T>(Object? json, T Function(Json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];
