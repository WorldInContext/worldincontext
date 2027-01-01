import 'package:flutter/painting.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import '../api.dart';
import '../culture/people_api.dart';
import '../json.dart';
import '../languages.dart';

/// The routes of the Rust API about parliaments.
class PoliticsApi {
  PoliticsApi(this._client);

  final ApiClient _client;

  /// Fails with the code `profile_unavailable` for a territory without known chamber that day.
  Future<List<Chamber>> chambers(String territoryId, {required DateTime day}) =>
      _client.get(
        ['v1', 'territories', territoryId, 'parliament'],
        query: {'at': isoDay(day)},
        decode: (json) => readList(json['chambers'], Chamber.fromJson),
      );

  /// The last ballots of every chamber until [day], with or without a known territory.
  Future<List<ChamberBallots>> ballots({
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'chambers'],
    query: {'at': isoDay(day)},
    decode: (json) => readList(json['chambers'], ChamberBallots.fromJson),
    cancellation: cancellation,
  );

  /// What mattered most in the chambers around [day].
  Future<Front> front({required DateTime day, Cancellation? cancellation}) =>
      _client.get(
        ['v1', 'front'],
        query: {'at': isoDay(day)},
        decode: Front.fromJson,
        cancellation: cancellation,
      );

  Future<Ballot> ballot(String id, {Cancellation? cancellation}) => _client.get(
    ['v1', 'ballots', id],
    decode: Ballot.fromJson,
    cancellation: cancellation,
  );

  /// The last laws until [day], and the texts under way then.
  Future<Laws> laws(String territoryId, {required DateTime day}) => _client.get(
    ['v1', 'territories', territoryId, 'laws'],
    query: {'at': isoDay(day)},
    decode: Laws.fromJson,
  );

  Future<LawText> text(String chamber, String code) => _client.get([
    'v1',
    'chambers',
    chamber,
    'texts',
    code,
  ], decode: LawText.fromJson);

  /// The last declaration of interests that was public on [day].
  Future<Declaration> declaration(Person person, {required DateTime day}) =>
      _client.get(
        ['v1', 'people', person.scheme, person.code, 'declaration'],
        query: {'at': isoDay(day)},
        decode: Declaration.fromJson,
      );

  /// The roles that had started on [day], the main ones first. Empty if none is known.
  /// The name of someone from a code. Null if nobody is known by it.
  Future<KnownPerson?> person(String scheme, String code) async {
    try {
      return await _client.get([
        'v1',
        'people',
        scheme,
        code,
      ], decode: KnownPerson.fromJson);
    } on ApiErrorResponse catch (error) {
      if (error.code == 'person_not_found') return null;
      rethrow;
    }
  }

  /// What is known of someone besides politics: their Wikidata item, and their life if it is told.
  Future<({String? item, PersonDetail? life})> besides(Person person) async {
    final Person(:scheme, :code) = person;
    final known = scheme == 'wikidata'
        ? (item: code, life: code)
        : switch (await this.person(scheme, code)) {
            final found? => (item: found.wikidata, life: found.biography),
            null => (item: null, life: null),
          };
    return (
      item: known.item,
      life: switch (known.life) {
        final code? => await PeopleApi(_client).find(code),
        null => null,
      },
    );
  }

  Future<List<CareerRole>> career(Person person, {required DateTime day}) =>
      _client.get(
        ['v1', 'people', person.scheme, person.code, 'career'],
        query: {'at': isoDay(day)},
        decode: (json) => readList(json['roles'], CareerRole.fromJson),
      );

  /// The last ones until [until].
  Future<List<PersonVote>> votes(Person person, {required DateTime until}) =>
      _client.get(
        ['v1', 'people', person.scheme, person.code, 'votes'],
        query: {'until': isoDay(until)},
        decode: (json) => readList(json['votes'], PersonVote.fromJson),
      );

  /// The organizations that several people declare, with what was public on [day].
  Future<Network> network({
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'network'],
    query: {'at': isoDay(day)},
    decode: Network.fromJson,
    cancellation: cancellation,
  );

  /// A part of the report of a sitting, after the passage [after].
  Future<Report> report(String chamber, String sitting, {int after = 0}) =>
      _client.get(
        ['v1', 'chambers', chamber, 'sittings', sitting, 'report'],
        query: {'after': '$after'},
        decode: Report.fromJson,
      );
}

/// Someone whose career, votes and declaration can be asked.
abstract interface class Person {
  String get scheme;
  String get code;
  String get name;
}

class KnownPerson implements Person {
  const KnownPerson({
    required this.scheme,
    required this.code,
    required this.name,
    this.biography,
    this.wikidata,
  });

  KnownPerson.fromJson(Json json)
    : scheme = json['scheme']! as String,
      code = json['code']! as String,
      name = json['name']! as String,
      biography = json['biography'] as String?,
      wikidata = json['wikidata'] as String?;

  @override
  final String scheme, code, name;

  /// The code of their life, if a source ties both. See [PeopleApi].
  final String? biography;

  /// Their Wikidata item, if a source ties both.
  final String? wikidata;
}

class Chamber {
  Chamber.fromJson(Json json)
    : code = json['code']! as String,
      _name = json['name']! as String,
      legislature = switch (json['legislature']) {
        null => null,
        final legislature => (legislature as Json)['name']! as String,
      },
      ballotsOn = readDay(json['ballots_on']),
      previousBallotsOn = readDay(json['previous_ballots_on']),
      nextBallotsOn = readDay(json['next_ballots_on']),
      ballots = readList(json['ballots'], BallotSummary.fromJson),
      sittings = readList(json['sittings'], Sitting.fromJson);

  final String code;
  final String _name;
  String get name => named(_name);
  final String? legislature;

  /// The day of [ballots]: it can be months before the day asked.
  final DateTime? ballotsOn;

  final DateTime? previousBallotsOn, nextBallotsOn;
  final List<BallotSummary> ballots;
  final List<Sitting> sittings;
}

class ChamberBallots {
  ChamberBallots.fromJson(Json json)
    : code = json['code']! as String,
      _name = json['name']! as String,
      day = readDay(json['ballots_on'])!,
      previousDay = readDay(json['previous_ballots_on']),
      nextDay = readDay(json['next_ballots_on']),
      ballots = readList(json['ballots'], BallotSummary.fromJson);

  final String code;
  final String _name;
  String get name => named(_name);

  /// The day of [ballots]: it can be months before the day asked.
  final DateTime day;

  final DateTime? previousDay, nextDay;

  /// The last one first.
  final List<BallotSummary> ballots;
}

/// The front page of a day.
class Front {
  Front.fromJson(Json json)
    : lead = switch (json['lead']) {
        final Json lead => Story.fromJson(lead),
        _ => null,
      },
      others = readList(json['others'], FrontBallot.fromJson),
      sources = readList(
        json['sources'],
        (source) => (
          code: source['code']! as String,
          publisher: source['publisher']! as String,
          license: source['license']! as String,
        ),
      );

  /// Null if no chamber decided on a text in the last days.
  final Story? lead;

  /// The other ballots of the week, the last ones first.
  final List<FrontBallot> others;

  final List<({String code, String publisher, String license})> sources;
}

/// The main ballot, and how it came to it.
class Story {
  Story.fromJson(Json json)
    : ballot = FrontBallot.fromJson(json['ballot']! as Json),
      territoryId = json['territory_id']! as String,
      before = readList(json['before'], FrontBallot.fromJson),
      changes = switch (json['changes']) {
        final Json changes => VoteChanges.fromJson(changes),
        _ => null,
      };

  final FrontBallot ballot;
  final String territoryId;

  /// Those on the same text, the first one first. Some can be missing.
  final List<FrontBallot> before;

  /// Null if they are not known.
  final VoteChanges? changes;
}

/// A ballot on a whole text, or a motion of censure.
class FrontBallot {
  FrontBallot.fromJson(Json json)
    : id = json['id']! as String,
      day = readDay(json['held_on'])!,
      chamber = json['chamber']! as String,
      _chamberName = json['chamber_name']! as String,
      subject = json['subject']! as String,
      stage = json['stage']! as String,
      isCensure = json['is_censure']! as bool,
      outcome = json['outcome']! as String,
      tally = Tally.fromJson(json),
      required = json['required'] as int?;

  final String id, chamber, subject, outcome;
  final String _chamberName;
  String get chamberName => named(_chamberName);

  /// Such as `nouvelle lecture`. Empty if it is not known.
  final String stage;
  final DateTime day;
  final bool isCensure;
  final Tally tally;

  /// Votes needed to adopt, if published.
  final int? required;
}

/// What those who voted in two ballots did.
class VoteChanges {
  VoteChanges.fromJson(Json json)
    : since = json['since']! as String,
      people = json['people']! as int,
      same = json['same']! as int,
      moves = readList(
        json['moves'],
        (move) => (
          was: move['was']! as String,
          became: move['became']! as String,
          people: move['people']! as int,
        ),
      );

  /// The first of the two ballots, among [Story.before].
  final String since;

  /// Those who voted both times, and those of them who voted the same way.
  final int people, same;

  final List<({String was, String became, int people})> moves;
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
      source = json['source']! as String,
      tally = Tally.fromJson(json);

  final String id, title, outcome;

  /// Its code.
  final String source;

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
      source = json['source']! as String,
      agenda = readList(json['agenda'], (item) => item['title']! as String);

  final String code, kind, title, status, source;
  final DateTime startsAt;

  /// If false, only the day of [startsAt] means something.
  final bool timeKnown;
  final bool hasReport;
  final List<String> agenda;
}

class Ballot {
  Ballot.fromJson(Json json)
    : summary = BallotSummary.fromJson(json),
      heldOn = readDay(json['held_on'])!,
      layout = json['chamber_layout']! as String,
      kind = json['kind']! as String,
      detail = json['detail']! as String,
      required = json['required'] as int?,
      textChamber = json['text_chamber'] as String?,
      textCode = json['text_code'] as String?,
      url = json['url']! as String,
      publisher = json['source_publisher']! as String,
      license = json['source_license']! as String,
      groups = readList(json['groups'], GroupResult.fromJson),
      votes = readList(json['votes'], Vote.fromJson);

  final BallotSummary summary;
  final DateTime heldOn;

  /// How the room of the chamber is set out. Empty if it is not known.
  final String layout;

  /// `full`, `dissenters` or `none`: which votes the source lists.
  final String detail;

  final String kind, url, publisher, license;
  final int? required;

  /// What [PoliticsApi.text] needs. Null if the text is not known.
  final String? textChamber, textCode;
  final List<GroupResult> groups;
  final List<Vote> votes;
}

class Laws {
  Laws.fromJson(Json json)
    : laws = readList(json['laws'], Law.fromJson),
      moving = readList(json['moving'], MovingText.fromJson);

  /// The latest first.
  final List<Law> laws;

  /// Those under way, the one that moved last first.
  final List<MovingText> moving;
}

class Law {
  Law.fromJson(Json json)
    : chamber = json['chamber']! as String,
      code = json['code']! as String,
      title = json['title']! as String,
      number = json['law_number']! as String,
      source = json['source']! as String,
      enactedOn = readDay(json['enacted_on'])!,
      inForceOn = readDay(json['in_force_on']);

  final String chamber, code, title, number, source;
  final DateTime enactedOn;

  /// Null if the source does not say.
  final DateTime? inForceOn;
}

class MovingText {
  MovingText.fromJson(Json json)
    : chamber = json['chamber']! as String,
      code = json['code']! as String,
      title = json['title']! as String,
      movedOn = readDay(json['moved_on'])!,
      step = json['step']! as String,
      source = json['source']! as String,
      body = json['body']! as String;

  final String chamber, code, title, step, body, source;
  final DateTime movedOn;
}

/// A text, with what every chamber did of it. Any of its words can be empty.
class LawText {
  LawText.fromJson(Json json)
    : title = json['title']! as String,
      kind = json['kind']! as String,
      status = json['status']! as String,
      number = json['law_number']! as String,
      summary = json['summary']! as String,
      documentUrl = json['document_url']! as String,
      publisher = json['source_publisher']! as String,
      source = json['source']! as String,
      license = json['source_license']! as String,
      pages = readList(
        json['pages'],
        (page) => (
          chamberName: page['chamber_name']! as String,
          url: page['url']! as String,
        ),
      ),
      steps = readList(json['steps'], TextStep.fromJson),
      ballots = readList(json['ballots'], TextBallot.fromJson);

  final String title, kind, status, number, summary, documentUrl;
  final String source, publisher, license;
  final List<({String chamberName, String url})> pages;
  final List<TextStep> steps;

  /// The last one first.
  final List<TextBallot> ballots;
}

class TextStep {
  TextStep.fromJson(Json json)
    : happenedOn = readDay(json['happened_on'])!,
      kind = json['kind']! as String,
      title = json['title']! as String,
      body = json['body']! as String,
      stage = json['stage']! as String,
      detail = json['detail']! as String,
      url = json['url']! as String;

  final DateTime happenedOn;
  final String kind, title, body, stage, detail, url;
}

class TextBallot {
  TextBallot.fromJson(Json json)
    : id = json['id']! as String,
      chamberName = json['chamber_name']! as String,
      heldOn = readDay(json['held_on'])!,
      number = json['number'] as int?,
      title = json['title']! as String,
      outcome = json['outcome']! as String,
      tally = Tally.fromJson(json);

  final String id, chamberName, title, outcome;
  final int? number;
  final DateTime heldOn;
  final Tally tally;
}

class GroupResult {
  GroupResult.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      position = json['position']! as String,
      color = readColor(json['color']),
      place = json['place'] as int?,
      members = json['members'] as int?,
      tally = Tally.fromJson(json);

  final String code, name, position;

  /// Null if the source gives none.
  final Color? color;

  /// From left to right in the chamber, from 1. Null if it is not known.
  final int? place;

  final int? members;
  final Tally tally;
}

class Vote implements Person {
  Vote.fromJson(Json json)
    : scheme = json['scheme']! as String,
      code = json['code']! as String,
      name = json['name']! as String,
      group = json['group_code'] as String?,
      position = json['position']! as String,
      byProxy = json['by_proxy']! as bool,
      intended = json['intended']! as String;

  @override
  final String scheme, code, name;

  final String position;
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
      filedOn = readDay(json['filed_on'])!,
      publishedOn = readDay(json['published_on']),
      url = json['url']! as String,
      publisher = json['source_publisher']! as String,
      source = json['source']! as String,
      license = json['source_license']! as String,
      interests = readList(json['interests'], Interest.fromJson);

  final String role, url, source, publisher, license;
  final DateTime filedOn;
  final DateTime? publishedOn;
  final List<Interest> interests;
}

/// What someone was, where and when, according to one source.
class CareerRole {
  CareerRole.fromJson(Json json)
    : title = json['title']! as String,
      role = json['role']! as String,
      isMain = json['is_main']! as bool,
      organization = json['organization']! as String,
      body = json['body']! as String,
      legislature = json['legislature']! as String,
      constituency = json['constituency']! as String,
      constituencyNumber = json['constituency_number']! as String,
      from = Bound.fromJson((json['period']! as Json)['from']! as Json),
      to = Bound.fromJson((json['period']! as Json)['to']! as Json),
      source = Source.fromJson(json['source']! as Json);

  /// Empty when the source does not say.
  final String title,
      organization,
      body,
      legislature,
      constituency,
      constituencyNumber;

  /// What [title] means, such as `minister`. `member` is the vaguest.
  final String role;

  /// Studies are not an office: [organization] is the school, [title] the degree.
  bool get isStudy => role == 'student';

  /// False for a committee, a study group and the like.
  final bool isMain;

  /// [from] is included, [to] is not.
  final Bound from, to;
  final Source source;

  /// Whether the role was held, or may have been, on [day].
  bool heldOn(DateTime day) =>
      to.latest?.isAfter(day) ?? to.precision == 'open';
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
    : heldOn = readDay(json['held_on'])!,
      title = json['title']! as String,
      outcome = json['outcome']! as String,
      source = json['source']! as String,
      group = json['group_name'] as String?,
      position = json['position']! as String,
      intended = json['intended']! as String;

  final DateTime heldOn;
  final String title, outcome, position, intended, source;
  final String? group;
}

class Report {
  Report.fromJson(Json json)
    : passages = readList(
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

/// Who declares what. Facts only: a link never says that an interest weighed on a vote.
class Network {
  const Network({
    required this.since,
    required this.declared,
    required this.people,
    required this.organizations,
    required this.sources,
  });

  factory Network.fromJson(Json json) {
    final people = readList(json['people'], NetworkPerson.fromJson);
    return Network(
      since: readDay(json['since'])!,
      declared: json['declared']! as int,
      people: people,
      organizations: readList(
        json['organizations'],
        (item) => NetworkOrganization(
          item['name']! as String,
          readList(
            item['links'],
            (link) => (
              person: people[link['person']! as int],
              kind: link['kind']! as String,
            ),
          ),
        ),
      ),
      sources: readList(
        json['sources'],
        (item) => (
          publisher: item['publisher']! as String,
          license: item['license']! as String,
          url: item['url']! as String,
          code: item['code']! as String,
        ),
      ),
    );
  }

  /// Someone who has not voted since then is not in it.
  final DateTime since;

  /// How many declarations were read, with or without a link.
  final int declared;

  final List<NetworkPerson> people;
  final List<NetworkOrganization> organizations;
  final List<({String publisher, String license, String url, String code})>
  sources;
}

/// Something that the network can be looked at from.
sealed class NetworkNode {
  String get name;
}

class NetworkPerson implements NetworkNode, Person {
  NetworkPerson({
    required this.scheme,
    required this.code,
    required this.name,
    required this.chamber,
    required this._chamberName,
    this.group,
  });

  factory NetworkPerson.fromJson(Json json) => NetworkPerson(
    scheme: json['scheme']! as String,
    code: json['code']! as String,
    name: json['name']! as String,
    chamber: json['chamber']! as String,
    chamberName: json['chamber_name']! as String,
    group: switch (json['group_name']) {
      null => null,
      final name => NetworkGroup(
        name as String,
        readColor(json['group_color']),
      ),
    },
  );

  @override
  final String scheme, code, name;

  final String chamber;
  final String _chamberName;
  String get chamberName => named(_chamberName);

  /// The one of their last vote.
  final NetworkGroup? group;
}

class NetworkGroup implements NetworkNode {
  const NetworkGroup(this.name, this.color);

  @override
  final String name;

  /// Null if the source gives none.
  final Color? color;

  @override
  bool operator ==(Object other) => other is NetworkGroup && other.name == name;

  @override
  int get hashCode => name.hashCode;
}

class NetworkOrganization implements NetworkNode {
  NetworkOrganization(this.name, this.links);

  @override
  final String name;

  /// Someone is there once for each kind of interest.
  final List<({NetworkPerson person, String kind})> links;

  late final Set<NetworkPerson> people = {
    for (final link in links) link.person,
  };
}
