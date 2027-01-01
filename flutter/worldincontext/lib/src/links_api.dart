import 'package:flutter/foundation.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'json.dart';
import 'languages.dart';

/// What ties the countries together: alliances, sanctions, trade, aid, migration. And who owns
/// the media, or the largest fortunes.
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
    query: {'at': isoDay(day), 'language': language.code},
    decode: Links.fromJson,
    cancellation: cancellation,
  );
}

class Links {
  Links.fromJson(Json json)
    : groups = readList(json['groups'], LinkGroup.fromJson),
      sources = {
        for (final source in readList(json['sources'], Source.fromJson))
          source.code: source,
      };

  /// In the order to show them.
  final List<LinkGroup> groups;

  /// By code.
  final Map<String, Source> sources;
}

/// Links of one kind, in one direction, from one source.
class LinkGroup {
  LinkGroup.fromJson(Json json)
    : kind = json['kind']! as String,
      _theme = json['theme']! as String,
      _name = json['name']! as String,
      _description = json['description']! as String,
      isOrigin = json['is_origin']! as bool,
      source = json['source']! as String,
      unit = json['unit']! as String,
      period = _period(json['period']),
      total = json['total'] as int?,
      links = readList(json['links'], Link.fromJson);

  final String kind;
  final String _description;
  String get description => named(_description);
  final String _name;
  String get name => named(_name);
  final String _theme;
  String get theme => named(_theme);
  final bool isOrigin;

  /// Code of the source.
  final String source;

  /// Empty for links without a value.
  final String unit;

  /// Of the values. Null without them, and when each link has its own.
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

  /// How long it lasts or, with a value, what it is about. Null when the group has one.
  final Period? period;

  final String evidence;
}

/// A territory, an organization, a media, a person who owns some, or a monument.
@immutable
class Party {
  const Party({
    required this.kind,
    required this.key,
    this.name = '',
    this.page,
  });

  const Party.territory(this.key) : kind = 'territory', name = '', page = null;

  /// By its Wikidata item.
  const Party.organization(String key) : this(kind: 'organization', key: key);

  /// By the key that the API gives with it.
  const Party.monument(String key) : this(kind: 'monument', key: key);

  Party.fromJson(Json json)
    : this(
        kind: json['kind']! as String,
        key: json['key']! as String,
        name: json['name']! as String,
        page: switch (json['page']) {
          final Json page => PartyPage(
            topic: page['topic']! as String,
            id: page['id']! as String,
          ),
          _ => null,
        },
      );

  final String kind, key, name;

  /// What is known of it besides its links. Null if there is nothing else.
  final PartyPage? page;

  bool get isTerritory => kind == 'territory';

  @override
  bool operator ==(Object other) =>
      other is Party && other.kind == kind && other.key == key;

  @override
  int get hashCode => Object.hash(kind, key);
}

/// A company, or what has a mark on the map.
@immutable
class PartyPage {
  const PartyPage({required this.topic, required this.id});

  /// The code of a topic.
  final String topic;
  final String id;

  bool get isCompany => topic == 'companies';
}

Period? _period(Object? json) =>
    json == null ? null : Period.fromJson(json as Json);
