import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';

/// The routes of the Rust API about parliaments.
class PoliticsApi {
  PoliticsApi(this._client);

  final ApiClient _client;

  /// Fails with the code `profile_unavailable` for a territory without known chamber that day.
  Future<List<Chamber>> chambers(String territoryId, {required DateTime day}) =>
      _client.get(
        ['v1', 'territories', territoryId, 'parliament'],
        query: {'at': isoDay(day)},
        decode: (json) => _list(json['chambers'], Chamber.fromJson),
      );

  Future<Ballot> ballot(String id) =>
      _client.get(['v1', 'ballots', id], decode: Ballot.fromJson);

  /// The last ones until [until].
  /// The last declaration of interests that was public on [day].
  Future<Declaration> declaration(Vote person, {required DateTime day}) =>
      _client.get(
        ['v1', 'people', person.scheme, person.code, 'declaration'],
        query: {'at': isoDay(day)},
        decode: Declaration.fromJson,
      );

  Future<List<PersonVote>> votes(Vote person, {required DateTime until}) =>
      _client.get(
        ['v1', 'people', person.scheme, person.code, 'votes'],
        query: {'until': isoDay(until)},
        decode: (json) => _list(json['votes'], PersonVote.fromJson),
      );

  /// A part of the report of a sitting, after the passage [after].
  Future<Report> report(String chamber, String sitting, {int after = 0}) =>
      _client.get(
        ['v1', 'chambers', chamber, 'sittings', sitting, 'report'],
        query: {'after': '$after'},
        decode: Report.fromJson,
      );
}

List<T> _list<T>(Object? json, T Function(Json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];

DateTime? _day(Object? json) => switch (json) {
  null => null,
  final Object day => DateTime.parse('${day}T00:00:00Z'),
};

class Chamber {
  Chamber.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      legislature = switch (json['legislature']) {
        null => null,
        final legislature => (legislature as Json)['name']! as String,
      },
      ballotsOn = _day(json['ballots_on']),
      previousBallotsOn = _day(json['previous_ballots_on']),
      nextBallotsOn = _day(json['next_ballots_on']),
      ballots = _list(json['ballots'], BallotSummary.fromJson),
      sittings = _list(json['sittings'], Sitting.fromJson);

  final String code, name;
  final String? legislature;

  /// The day of [ballots]: it can be months before the day asked.
  final DateTime? ballotsOn;

  final DateTime? previousBallotsOn, nextBallotsOn;
  final List<BallotSummary> ballots;
  final List<Sitting> sittings;
}

/// Null when the source does not publish a number.
class Tally {
  Tally.fromJson(Json json)
    : votesFor = json['votes_for'] as int?,
      against = json['votes_against'] as int?,
      abstentions = json['abstentions'] as int?;

  final int? votesFor, against, abstentions;
}

class BallotSummary {
  BallotSummary.fromJson(Json json)
    : id = json['id']! as String,
      number = json['number'] as int?,
      title = json['title']! as String,
      outcome = json['outcome']! as String,
      tally = Tally.fromJson(json);

  final String id, title, outcome;
  final int? number;
  final Tally tally;
}

class Sitting {
  Sitting.fromJson(Json json)
    : code = json['code']! as String,
      kind = json['kind']! as String,
      title = json['title']! as String,
      startsAt = DateTime.parse(json['starts_at']! as String),
      timeKnown = json['time_known']! as bool,
      status = json['status']! as String,
      hasReport = json['has_report']! as bool,
      agenda = _list(json['agenda'], (item) => item['title']! as String);

  final String code, kind, title, status;
  final DateTime startsAt;

  /// If false, only the day of [startsAt] means something.
  final bool timeKnown;
  final bool hasReport;
  final List<String> agenda;
}

class Ballot {
  Ballot.fromJson(Json json)
    : summary = BallotSummary.fromJson(json),
      heldOn = _day(json['held_on'])!,
      kind = json['kind']! as String,
      detail = json['detail']! as String,
      required = json['required'] as int?,
      url = json['url']! as String,
      publisher = json['source_publisher']! as String,
      license = json['source_license']! as String,
      groups = _list(json['groups'], GroupResult.fromJson),
      votes = _list(json['votes'], Vote.fromJson);

  final BallotSummary summary;
  final DateTime heldOn;

  /// `full`, `dissenters` or `none`: which votes the source lists.
  final String detail;

  final String kind, url, publisher, license;
  final int? required;
  final List<GroupResult> groups;
  final List<Vote> votes;
}

class GroupResult {
  GroupResult.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      position = json['position']! as String,
      tally = Tally.fromJson(json);

  final String code, name, position;
  final Tally tally;
}

class Vote {
  Vote.fromJson(Json json)
    : scheme = json['scheme']! as String,
      code = json['code']! as String,
      name = json['name']! as String,
      group = json['group_code'] as String?,
      position = json['position']! as String,
      byProxy = json['by_proxy']! as bool,
      intended = json['intended']! as String;

  final String scheme, code, name, position;
  final String? group;
  final bool byProxy;

  /// What the person said later that they meant to vote, or empty.
  final String intended;
}

/// What someone declared of their interests. Facts only: it never says that one of them weighed
/// on a vote, and neither must the application.
class Declaration {
  Declaration.fromJson(Json json)
    : role = json['role']! as String,
      filedOn = _day(json['filed_on'])!,
      publishedOn = _day(json['published_on']),
      url = json['url']! as String,
      publisher = json['source_publisher']! as String,
      license = json['source_license']! as String,
      interests = _list(json['interests'], Interest.fromJson);

  final String role, url, publisher, license;
  final DateTime filedOn;
  final DateTime? publishedOn;
  final List<Interest> interests;
}

class Interest {
  Interest.fromJson(Json json)
    : kind = json['kind']! as String,
      organization = json['organization']! as String,
      activity = json['activity']! as String,
      starts = json['starts']! as String,
      ends = json['ends']! as String;

  /// [starts] and [ends] are ISO 8601, as precise as declared, or empty.
  final String kind, organization, activity, starts, ends;
}

class PersonVote {
  PersonVote.fromJson(Json json)
    : heldOn = _day(json['held_on'])!,
      title = json['title']! as String,
      outcome = json['outcome']! as String,
      group = json['group_name'] as String?,
      position = json['position']! as String,
      intended = json['intended']! as String;

  final DateTime heldOn;
  final String title, outcome, position, intended;
  final String? group;
}

class Report {
  Report.fromJson(Json json)
    : passages = _list(
        json['passages'],
        (item) => (
          speaker: item['speaker']! as String,
          heading: item['heading']! as String,
          content: item['content']! as String,
        ),
      ),
      next = json['next'] as int?;

  final List<({String speaker, String heading, String content})> passages;

  /// Where the next part starts. Null at the end.
  final int? next;
}
