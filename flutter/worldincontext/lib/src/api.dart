import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/painting.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

import 'culture/heritage_api.dart';
import 'politics/elections_api.dart';
import 'networks/infrastructures_api.dart';
import 'links_api.dart';
import 'politics/politics_api.dart';
import 'lines.dart';
import 'progress_api.dart';
import 'race.dart';

/// The Rust API of the product: `contracts/worldincontext/v1/openapi.json`.
class WorldApi {
  WorldApi(this._client);

  final ApiClient _client;

  late final politics = PoliticsApi(_client);
  late final links = LinksApi(_client);
  late final heritage = HeritageApi(_client);
  late final infrastructures = InfrastructuresApi(_client);
  late final progress = ProgressApi(_client);

  late final elections = ElectionsApi(_client);

  /// The viewpoints that borders can be drawn from.
  Future<List<Perspective>> perspectives() => _client.get([
    'v1',
    'queries',
    'perspectives',
  ], decode: (json) => _list(json['rows'], Perspective.fromJson));

  /// What can be shown, in the order to offer it.
  Future<List<Indicator>> indicators() => _client.get([
    'v1',
    'indicators',
  ], decode: (json) => _list(json['indicators'], Indicator.fromJson));

  /// Every subject, in the order of the lines of the application.
  Future<List<Topic>> topics() => _client.get([
    'v1',
    'topics',
  ], decode: (json) => _list(json['topics'], Topic.fromJson));

  /// [indicator] is null when none is published.
  Future<Timeline> timeline({
    required String perspective,
    required String? indicator,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'timeline'],
    query: {'perspective': perspective, 'indicator': ?indicator},
    decode: Timeline.fromJson,
    cancellation: cancellation,
  );

  /// [within] is a territory, to draw only what it is divided into.
  Future<WorldMap> map({
    required DateTime day,
    required String perspective,
    required String? indicator,
    required String language,
    String? within,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'map'],
    query: {
      'at': isoDay(day),
      'perspective': perspective,
      'indicator': ?indicator,
      'language': language,
      'within': ?within,
    },
    decode: WorldMap.fromJson,
    cancellation: cancellation,
  );

  /// The countries of the map of [day], ranked on every year.
  Future<Race> race({
    required String indicator,
    required String perspective,
    required DateTime day,
    required String language,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'race'],
    query: {
      'indicator': indicator,
      'perspective': perspective,
      'at': isoDay(day),
      'language': language,
    },
    decode: Race.fromJson,
    cancellation: cancellation,
  );

  /// Fails with the code `profile_unavailable` if it cannot be opened that day.
  Future<Profile> profile(
    String territoryId, {
    required DateTime day,
    required String language,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId],
    query: {'at': isoDay(day), 'language': language},
    decode: Profile.fromJson,
    cancellation: cancellation,
  );

  /// Where it stands among the territories of the same map, by code of indicator.
  Future<Map<String, Rank>> ranks(
    String territoryId, {
    required DateTime day,
    required String perspective,
    String? within,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId, 'ranks'],
    query: {'at': isoDay(day), 'perspective': perspective, 'within': ?within},
    decode: (json) => {
      for (final rank in _list(json['ranks'], Rank.fromJson))
        rank.indicator: rank,
    },
    cancellation: cancellation,
  );

  /// Who was in charge that day. Without any office if it is not known.
  Future<Government> government(
    String territoryId, {
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId, 'government'],
    query: {'at': isoDay(day)},
    decode: Government.fromJson,
    cancellation: cancellation,
  );

  /// Its flags and coats of arms that day. Empty if none is known.
  Future<List<Emblem>> emblems(
    String territoryId, {
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId, 'emblems'],
    query: {'at': isoDay(day)},
    decode: (json) => _list(json['emblems'], Emblem.fromJson),
    cancellation: cancellation,
  );

  /// Where there are works, or other lines of this [nature]. [search] is empty for all of them.
  Future<WorkPlaces> workPlaces({
    required DateTime day,
    required WorkNature nature,
    required String search,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'works'],
    query: {
      'at': isoDay(day),
      'nature': nature.name,
      if (search.isNotEmpty) 'search': search,
    },
    decode: WorkPlaces.fromJson,
    cancellation: cancellation,
  );

  Future<PlaceWorks> worksOf(
    int placeId, {
    required DateTime day,
    required WorkNature nature,
    required String search,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'works', 'places', '$placeId'],
    query: {
      'at': isoDay(day),
      'nature': nature.name,
      if (search.isNotEmpty) 'search': search,
    },
    decode: PlaceWorks.fromJson,
    cancellation: cancellation,
  );

  /// What was happening in the world that day.
  Future<Events> events({required DateTime day, Cancellation? cancellation}) =>
      _client.get(
        ['v1', 'events'],
        query: {'at': isoDay(day)},
        decode: Events.fromJson,
        cancellation: cancellation,
      );

  /// Where the fighting was around that day.
  Future<ConflictZones> conflictZones({
    required DateTime day,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'conflict-zones'],
    query: {'at': isoDay(day)},
    decode: ConflictZones.fromJson,
    cancellation: cancellation,
  );

  /// The whole history of a territory, inside its outline of that day.
  Future<Events> eventsOf(
    String territoryId, {
    required DateTime day,
    required String perspective,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', 'territories', territoryId, 'events'],
    query: {'at': isoDay(day), 'perspective': perspective},
    decode: Events.fromJson,
    cancellation: cancellation,
  );

  /// Those of [territoryId], or of the whole world.
  Future<Companies> companies({
    required OrganizationKind kind,
    required DateTime day,
    required String perspective,
    String? territoryId,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', kind.name],
    query: {
      'at': isoDay(day),
      'perspective': perspective,
      'territory_id': ?territoryId,
      'limit': '10000',
    },
    decode: Companies.fromJson,
    cancellation: cancellation,
  );

  /// Everything the sources say of a company, the most recent first.
  Future<List<CompanyFact>> company(
    String id, {
    required OrganizationKind kind,
    Cancellation? cancellation,
  }) => _client.get(
    ['v1', kind.name, id],
    decode: (json) => _list(json['facts'], CompanyFact.fromJson),
    cancellation: cancellation,
  );
}

typedef Json = Map<String, Object?>;

String isoDay(DateTime day) => day.toIso8601String().substring(0, 10);

List<T> _list<T>(Object? json, T Function(Json) decode) => [
  for (final item in json! as List<Object?>) decode(item! as Json),
];

List<String> _strings(Object? json) => (json! as List<Object?>).cast<String>();

DateTime? _day(Object? json) => switch (json) {
  null => null,
  final String day => DateTime.parse('${day}T00:00:00Z'),
  _ => throw FormatException('Not a day: $json'),
};

LatLng? _point(Object? json) => json == null
    ? null
    : GeoShape.fromGeoJson({'type': 'Point', 'coordinates': json})
          .points
          .single;

class Perspective {
  const Perspective({
    required this.key,
    required this.name,
    required this.description,
    this.byParent = false,
  });

  Perspective.fromJson(Json json)
    : key = json['key']! as String,
      name = json['name']! as String,
      description = json['description']! as String,
      byParent = json['by_parent']! as bool;

  final String key, name, description;

  /// Whether it can only be drawn inside a territory: see [Territory.divisions].
  final bool byParent;
}

/// What is measured, and how to show it. An administrator adds one and changes it at any time:
/// nothing in this application may depend on its code.
class Indicator {
  Indicator.fromJson(Json json) : this._(json, json['scale']! as Json);

  Indicator._(Json json, Json scale)
    : code = json['code']! as String,
      name = json['name']! as String,
      definition = json['definition']! as String,
      theme = json['theme']! as String,
      unit = Unit.fromJson(json['unit']! as Json),
      decimals = json['decimals'] as int?,
      limits = [
        for (final limit in _strings(scale['limits'])) num.parse(limit),
      ],
      high = _color(scale['high']),
      low = _color(scale['low']),
      isYearly = json['is_yearly']! as bool,
      dimensions = _list(json['dimensions'], Dimension.fromJson);

  final String code, name;

  /// Empty if it is not given.
  final String definition;

  /// The indicators of a theme are shown together. Empty if there is none.
  final String theme;

  /// The unit of the figures on the map.
  final Unit unit;

  /// Most decimals to show. Null for those of the source.
  final int? decimals;

  /// Where each colour of the map starts after the first one.
  final List<num> limits;

  /// The colours of the highest and lowest figures. See [ColorScale].
  final Color? high, low;

  /// Whether the countries can be ranked year after year. Not for an epidemic.
  final bool isYearly;

  /// What its figures can be broken down by. Often empty.
  final List<Dimension> dimensions;
}

/// An axis along which a total is broken down, such as the function of the public spending.
class Dimension {
  Dimension.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      _names = {
        for (final value in _list(json['values'], (value) => value))
          value['code']! as String: value['name']! as String,
      };

  /// A key of [Figure.dimensions].
  final String code;
  final String name;
  final Map<String, String> _names;

  /// The name of a value of [Figure.dimensions]. The code itself if it was added since.
  String nameOf(String code) => _names[code] ?? code;
}

Color? _color(Object? json) => switch (json) {
  null => null,
  final String color => Color(
    0xFF000000 | int.parse(color.substring(1), radix: 16),
  ),
  _ => throw FormatException('Not a colour: $json'),
};

class Unit {
  Unit.fromJson(Json json)
    : name = json['name']! as String,
      symbol = json['symbol']! as String;

  final String name;

  /// Empty if there is none.
  final String symbol;

  /// What to write after a figure.
  String get label => symbol.isEmpty ? name : symbol;
}

/// The days worth offering to the user.
class Timeline {
  Timeline.fromJson(Json json)
    : firstDay = _day(json['first_day']),
      lastDay = _day(json['last_day']),
      startDay = _day(json['start_day']),
      figures = _list(
        json['figures'],
        (range) => (from: _day(range['from']), to: _day(range['to'])),
      );

  /// The days with borders. No first day if there are none, no last day if some still stand.
  final DateTime? firstDay, lastDay;

  /// The day to show first: a recent one with figures for most territories. Null without any.
  final DateTime? startDay;

  /// When the indicator has figures, from the oldest. `to` is not included.
  final List<({DateTime? from, DateTime? to})> figures;
}

class WorldMap {
  WorldMap.fromJson(Json json)
    : this._(
        json['context']! as Json,
        _list(json['features'], Territory.fromJson),
      );

  WorldMap._(Json context, this.territories)
    : day = _day(context['at'])!,
      perspective = Perspective.fromJson(context['perspective']! as Json),
      indicator = context['indicator'] as String?,
      within = context['within'] as String?,
      sources = _strings(context['sources']),
      figureSources = _list(context['figure_sources'], Source.fromJson);

  final DateTime day;
  final Perspective perspective;

  /// The territory whose divisions are drawn. Null for the whole map.
  final String? within;

  /// The code of the indicator that [Territory.figure] is about.
  final String? indicator;

  /// The sources of the figures. Some licences require to show them.
  final List<Source> figureSources;

  /// Citations of the sources of the borders. Some licences require to show them.
  final List<String> sources;

  /// A territory appears twice when the date of a border change is uncertain.
  final List<Territory> territories;
}

/// What happened: epidemics, wars, battles, revolutions, treaties, earthquakes, eruptions.
class Events {
  Events.fromJson(Json json)
    : events = _list(json['events'], WorldEvent.fromJson),
      sources = _list(json['sources'], EventSource.fromJson),
      pointSources = _strings(json['point_sources']);

  /// The oldest first.
  final List<WorldEvent> events;

  /// Every one, even without events.
  final List<EventSource> sources;

  /// Citations of the sources of the points. Some licences require to show them.
  final List<String> pointSources;

  /// The sources of [events].
  Iterable<EventSource> get used => sources.where(
    (source) => events.any((event) => event.source == source.code),
  );
}

class WorldEvent {
  WorldEvent.fromJson(Json json)
    : id = json['id']! as int,
      kind = json['category']! as String,
      category = json['category_name']! as String,
      title = json['title']! as String,
      location = json['location']! as String,
      places = _list(json['places'], EventPlace.fromJson),
      deaths = json['deaths'] as int?,
      deathsBelow = json['deaths_below'] as int?,
      citation = json['citation']! as String,
      note = json['note']! as String,
      period = Period.fromJson(json['period']! as Json),
      source = json['source']! as String;

  final int id;

  /// The code of its [category], such as `treaty`.
  final String kind;
  final String category, title;

  /// Told by an encyclopedia the very day, among the news.
  bool get isNews => kind == 'news';

  /// Where it happened, in the words of the source. Empty if it does not say.
  final String location;

  /// Those recognized in [location]: some can be missing.
  final List<EventPlace> places;

  /// Of the whole event. Null if the source gives no number.
  final int? deaths;

  /// When the source only says that there were fewer deaths than this.
  final int? deathsBelow;

  /// The works that the source relies on, and its remark. Empty if there are none.
  final String citation, note;

  final Period period;

  /// The code of its [EventSource].
  final String source;

  bool get isEarthquake => kind == 'earthquake';

  /// Neither made nor carried by people.
  bool get isNatural =>
      isEarthquake || kind == 'eruption' || kind == 'volcanic-accident';

  /// Whether to say how many died, even if nobody knows. A treaty kills no one, and nearly all the
  /// earthquakes and eruptions without a number did not either. The title of the news says it.
  bool get tellsDeaths =>
      !const {'treaty', 'invention', 'news'}.contains(kind) &&
      (!isNatural || deaths != null || deathsBelow != null);

  /// An earthquake is shown long after its day: only its own date tells.
  bool get hasUnknownDays =>
      isEarthquake ? period.from.precision != 'day' : !period.certain;
}

/// Where the fighting was around a day, war by war.
class ConflictZones {
  ConflictZones.fromJson(Json json)
    : zones = _list(json['zones'], ConflictZone.fromJson),
      sources = _list(json['sources'], EventSource.fromJson);

  final List<ConflictZone> zones;

  /// Every source of events. Some licences require to show those of the zones.
  final List<EventSource> sources;

  /// The sources of [zones].
  Iterable<EventSource> get used => sources.where(
    (source) => zones.any((zone) => zone.source == source.code),
  );
}

class ConflictZone {
  ConflictZone.fromJson(Json json)
    : id = json['id']! as int,
      title = json['title']! as String,
      fights = json['fights']! as int,
      ongoingFights = json['ongoing_fights']! as int,
      deaths = json['deaths'] as int?,
      shape = GeoShape.fromGeoJson(json['shape']! as Json),
      ongoingShape = switch (json['ongoing_shape']) {
        final Json shape => GeoShape.fromGeoJson(shape),
        _ => null,
      },
      source = json['source']! as String;

  final int id;

  /// The war, or the fight when its war is not known.
  final String title;

  /// Battles known in the six months before and after, and those of that very day. None when the
  /// source counts the fights of each month.
  final int fights, ongoingFights;

  /// In the fights of these months. Null if the source does not say.
  final int? deaths;

  /// The land near the fights: not a front line.
  final GeoShape shape;

  /// The same for the fights of that day, or of that month. Null if there is none.
  final GeoShape? ongoingShape;

  /// The code of its [EventSource].
  final String source;
}

class EventPlace {
  EventPlace.fromJson(Json json)
    : id = json['id']! as int,
      name = json['name']! as String,
      point = _point(json['point']);

  final int id;

  /// Empty if it is not known.
  final String name;

  /// Null if there is nothing to draw.
  final LatLng? point;
}

class EventSource {
  EventSource.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      publisher = json['publisher']! as String,
      url = json['url']! as String,
      license = json['license']! as String,
      note = json['note']! as String;

  /// Empty when it is not known.
  final String code, name, publisher, url, license, note;
}

/// What the API lists in the same form: organizations, where they sat on a day.
enum OrganizationKind { companies, institutions }

/// The companies of a day, where their headquarters were.
class Companies {
  Companies.fromJson(Json json)
    : total = json['total']! as int,
      companies = _list(json['companies'], CompanyPoint.fromJson),
      sources = _list(json['sources'], Source.fromJson);

  /// More than [companies] when the list was cut.
  final int total;

  /// Those with the most employees first.
  final List<CompanyPoint> companies;

  /// Some licences require to show them.
  final List<Source> sources;
}

class CompanyPoint {
  CompanyPoint.fromJson(Json json)
    : id = json['id']! as String,
      name = json['name']! as String,
      activity = json['activity']! as String,
      place = json['place']! as String,
      certain = json['certainly_valid']! as bool,
      point = LatLng(
        (json['latitude']! as num).toDouble(),
        (json['longitude']! as num).toDouble(),
      );

  final String id;

  /// False when it is only possible that it was there on that day.
  final bool certain;

  /// Empty when it is not known.
  final String name, activity, place;

  final LatLng point;
}

/// Something that a source says of a company.
class CompanyFact {
  CompanyFact.fromJson(Json json)
    : kind = json['kind']! as String,
      value = json['value']! as String,
      label = json['label']! as String,
      country = json['country']! as String,
      isApproximate = json['is_approximate'] as bool?,
      from = Bound.fromJson((json['period']! as Json)['from']! as Json),
      to = Bound.fromJson((json['period']! as Json)['to']! as Json),
      source = Source.fromJson(json['source']! as Json);

  /// `code`, `life`, `headquarters`, `name`, `activity`, `legal-form`, `workforce` or another.
  final String kind;

  /// [label] is what [value] means, when it is a code.
  final String value, label, country;

  /// For `headquarters`: true if the mark is not at their address.
  final bool? isApproximate;

  /// [from] is included, [to] is not.
  final Bound from, to;

  final Source source;
}

/// The names of a territory on a day.
class Names {
  const Names(this.known, {this.language});

  /// In the language asked if the API has one. Otherwise in one other language, that must be
  /// told to the user: English if possible, since it is the most widely read.
  factory Names.fromJson(Json json) {
    final names = _strings(json['names']);
    final others = _list(
      json['other_names'],
      (name) => (name['language']! as String, name['name']! as String),
    );
    if (names.isNotEmpty || others.isEmpty) return Names(names);
    final languages = {for (final (language, _) in others) language};
    final language = languages.contains('en') ? 'en' : languages.first;
    return Names([
      for (final (other, name) in others)
        if (other == language) name,
    ], language: language);
  }

  /// Several when the date of a change is uncertain; none if there is none in any language.
  final List<String> known;

  /// The language of [known] when it is not the one asked.
  final String? language;
}

class Territory {
  Territory.fromJson(Json json)
    : this._(json['properties']! as Json, json['geometry']! as Json);

  Territory._(Json properties, Json geometry)
    : id = properties['territory_id']! as String,
      names = Names.fromJson(properties),
      certain = properties['certainly_valid']! as bool,
      hasFigures = properties['opens_profile']! as bool,
      figure = switch (properties['figure']) {
        null => null,
        final figure => MapFigure.fromJson(figure as Json),
      },
      coverage = Coverage.fromJson(properties['coverage']! as Json),
      divisions = _list(properties['divisions'], Division.fromJson),
      openDomains = _strings(properties['open_domains']),
      shape = GeoShape.fromGeoJson(geometry);

  final String id;

  final Names names;

  /// False if this shape is only possible on that day.
  final bool certain;

  /// Whether any indicator has figures to open, even older ones.
  final bool hasFigures;

  /// For the indicator of the map. Null if there is none to compare.
  final MapFigure? figure;

  /// For the indicator of the map.
  final Coverage coverage;

  /// What can be opened besides the indicators, such as `government`.
  final List<String> openDomains;

  /// What can be drawn inside it. Often empty.
  final List<Division> divisions;

  final GeoShape shape;

  /// Whether it has a profile.
  bool get hasProfile => hasFigures || openDomains.isNotEmpty;

  /// Whether there is something to see: a profile, or what it is divided into.
  bool get canOpen => hasProfile || divisions.isNotEmpty;
}

/// The parts of a territory, from one viewpoint: its regions, its municipalities…
class Division {
  Division.fromJson(Json json)
    : perspective = json['perspective']! as String,
      name = json['name']! as String,
      territories = json['territories']! as int;

  /// The key of the viewpoint.
  final String perspective;

  final String name;

  /// How many parts there are.
  final int territories;
}

/// The figure that a territory is coloured with: the first one of its profile.
class MapFigure {
  MapFigure.fromJson(Json json)
    : value = json['value'] as String?,
      status = json['status']! as String;

  /// The exact number. Null if there is none: [status] says why.
  final String? value;
  final String status;
}

class Coverage {
  Coverage.fromJson(Json json)
    : status = json['status']! as String,
      lastDay = _day(json['last_day']);

  /// Only describes the data. What can be done is in [Territory.canOpen].
  final String status;

  /// The day of the last figures, when they are all older than the day asked.
  final DateTime? lastDay;
}

class Profile {
  Profile.fromJson(Json json)
    : names = Names.fromJson(json),
      indicators = _list(json['indicators'], IndicatorFigures.fromJson);

  final Names names;

  /// Every published one, in the order to show them.
  final List<IndicatorFigures> indicators;
}

/// The place of a territory for one indicator, 1 for the highest figure.
class Rank {
  Rank.fromJson(Json json)
    : indicator = json['indicator']! as String,
      rank = json['rank']! as int,
      among = json['among']! as int,
      isTied = json['tied']! as int > 0;

  /// The code of an [Indicator].
  final String indicator;

  final int rank;

  /// How many territories have a figure, this one included.
  final int among;

  /// Whether others have the same figure.
  final bool isTied;
}

class IndicatorFigures {
  IndicatorFigures.fromJson(Json json)
    : indicator = json['indicator']! as String,
      lastDay = _day(json['last_day']),
      figures = _list(json['figures'], Figure.fromJson);

  /// The code of an [Indicator].
  final String indicator;

  /// The day of [figures], when they are all older than the day asked.
  final DateTime? lastDay;

  /// One per series, the reference first: never add or average them. Empty if there is none.
  final List<Figure> figures;

  /// Those that are not a part of another.
  List<Figure> get totals =>
      figures.where((figure) => figure.dimensions.isEmpty).toList();
}

class Figure {
  Figure.fromJson(Json json)
    : value = json['value'] as String?,
      status = json['status']! as String,
      unit = Unit.fromJson(json['unit']! as Json),
      population = json['population']! as String,
      dimensions = json['dimensions']! as Json,
      period = Period.fromJson(json['period']! as Json),
      isEarlier = json['is_earlier']! as bool,
      publishedOn = _day(json['published_on']),
      method = switch (json['method']) {
        null => null,
        final method => '${(method as Json)['code']} ${method['version']}',
      },
      role = json['role']! as String,
      source = Source.fromJson(json['source']! as Json);

  /// The exact number, never rounded. Null if there is none: [status] says why.
  final String? value;

  final String status;
  final Unit unit;

  /// Who is counted. Empty if the source does not say.
  final String population;

  /// The codes of what it is a part for: see [Dimension]. Empty for a total.
  final Map<String, Object?> dimensions;
  final Period period;

  /// Whether it was measured before the day asked, and is still the latest one.
  final bool isEarlier;
  final DateTime? publishedOn;
  final String? method;

  /// `reference`, `enrichment` or `validation`, among the figures of the same indicator.
  final String role;
  final Source source;
}

class Emblem {
  Emblem.fromJson(Json json) : this._(json, json['image']! as Json);

  Emblem._(Json json, Json image)
    : isFlag = json['kind'] == 'flag',
      isUnofficial = json['is_unofficial']! as bool,
      period = Period.fromJson(json['period']! as Json),
      image = base64Decode(image['content']! as String),
      author = image['author']! as String,
      license = image['license']! as String,
      pageUrl = image['page_url']! as String,
      restrictions = _strings(image['restrictions']);

  /// Otherwise a coat of arms: never call it a flag.
  final bool isFlag;

  /// Known to be a proposal or a custom. False does not mean that it is official.
  final bool isUnofficial;

  /// When it was in use. An `unknown` bound means that it can be of another time.
  final Period period;

  final Uint8List image;

  /// To show with the image. The author is empty if it is not known.
  final String author, license;

  /// Where the original is.
  final String pageUrl;

  /// Limits other than copyright, such as `nazi`.
  final List<String> restrictions;
}

class Government {
  Government.fromJson(Json json)
    : offices = _list(json['offices'], Office.fromJson);

  final List<Office> offices;
}

class Office {
  Office.fromJson(Json json)
    : role = json['role']! as String,
      name = json['role_name']! as String,
      isShared = json['is_shared']! as bool,
      holders = _list(json['holders'], Holder.fromJson);

  final String role, name;

  /// Whether several people normally hold it together, such as a government.
  final bool isShared;

  /// Those of the most trusted source first.
  final List<Holder> holders;
}

class Holder {
  Holder.fromJson(Json json)
    : id = json['person_id']! as String,
      name = json['name']! as String,
      career = switch (json['career']) {
        final Json code => KnownPerson(
          scheme: code['scheme']! as String,
          code: code['code']! as String,
          name: json['name']! as String,
        ),
        _ => null,
      },
      terms = _list(json['terms'], Term.fromJson);

  final String id, name;

  /// Whose career to ask for. Null if none is known.
  final Person? career;

  /// What each source says, the most trusted one first. Never empty.
  final List<Term> terms;
}

class Term {
  Term.fromJson(Json json)
    : title = json['title']! as String,
      evidence = json['evidence']! as String,
      period = Period.fromJson(json['period']! as Json),
      source = Source.fromJson(json['source']! as Json);

  /// In the words of the source. Empty if it adds nothing to the office.
  final String title;

  /// A web page that shows this term, or empty.
  final String evidence;

  final Period period;
  final Source source;
}

class Period {
  Period.fromJson(Json json)
    : from = Bound.fromJson(json['from']! as Json),
      to = Bound.fromJson(json['to']! as Json),
      certain = json['certainly_valid']! as bool;

  /// [from] is included, [to] is not.
  final Bound from, to;

  /// False if the figure is only possibly valid on the day asked.
  final bool certain;
}

class Bound {
  Bound.fromJson(Json json)
    : earliest = _day(json['earliest']),
      latest = _day(json['latest']),
      precision = json['precision']! as String;

  final DateTime? earliest, latest;
  final String precision;
}

class Source {
  Source.fromJson(Json json)
    : name = json['name']! as String,
      publisher = json['publisher']! as String,
      url = json['url']! as String,
      license = json['license']! as String,
      authority = json['authority'] as String?;

  /// Empty when it is not known.
  final String name, publisher, url, license;

  /// `official`, `international` or `community` for this territory. Null if it was not said.
  final String? authority;

  bool get isOfficial => authority == 'official';
}

/// What public money pays for: public works, other contracts or grants.
enum WorkNature { works, purchases, grants }

class WorkPlaces {
  WorkPlaces.fromJson(Json json)
    : sources = _list(json['sources'], WorkSource.fromJson),
      pointSources = _strings(json['point_sources']),
      places = _list(json['places'], WorkPlace.fromJson),
      withoutPlace = json['works_without_place']! as int;

  /// Every one, even without works on that day.
  final List<WorkSource> sources;

  /// Citations of the sources of the points. Some licences require to show them.
  final List<String> pointSources;

  final List<WorkPlace> places;

  /// The number of works whose source gives no place.
  final int withoutPlace;

  int get count => places.fold(withoutPlace, (sum, place) => sum + place.works);
}

class WorkSource {
  WorkSource.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      publisher = json['publisher']! as String,
      url = json['url']! as String,
      license = json['license']! as String,
      note = json['note']! as String,
      firstDay = _day(json['first_day']),
      lastDay = _day(json['last_day']);

  final String code;

  /// Empty when it is not known.
  final String name, publisher, url, license;

  /// What a reader must know, such as which works are left out.
  final String note;

  /// The days with works, both included. Null if there is no limit.
  final DateTime? firstDay, lastDay;
}

class WorkPlace {
  WorkPlace.fromJson(Json json)
    : id = json['id']! as int,
      code = json['code']! as String,
      name = json['name']! as String,
      level = json['level']! as String,
      point = _point(json['point']),
      works = json['works']! as int;

  final int id;

  /// [name] is empty when it is not known.
  final String code, name;

  /// How precise the place is, such as `municipality`.
  final String level;

  /// Where to draw the mark. Null if there is nothing to draw.
  final LatLng? point;

  /// The number of works.
  final int works;
}

class PlaceWorks {
  PlaceWorks.fromJson(Json json)
    : amountKinds = _list(json['amount_kinds'], AmountKind.fromJson),
      works = _list(json['works'], Work.fromJson),
      total = json['total']! as int;

  /// In the order to show them.
  final List<AmountKind> amountKinds;

  /// From the largest amount. Several can describe the same works: never add them.
  final List<Work> works;

  /// How many there are. Beyond a thousand, [works] only has the largest ones.
  final int total;
}

class AmountKind {
  AmountKind.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      description = json['description']! as String,
      isCost = json['is_cost']! as bool;

  final String code, name, description;

  /// False for a part of the funding, such as a grant.
  final bool isCost;
}

class Work {
  Work.fromJson(Json json)
    : title = json['title']! as String,
      owner = json['owner']! as String,
      program = json['program']! as String,
      reference = json['reference']! as String,
      amounts = _list(json['amounts'], Amount.fromJson),
      contractors = _list(json['contractors'], Contractor.fromJson),
      period = Period.fromJson(json['period']! as Json),
      source = json['source']! as String;

  /// Empty when the source does not say, except [title].
  final String title, owner, program, reference;

  /// One of each kind at most, only those that the source gives.
  final List<Amount> amounts;

  /// The companies chosen for the works, or who receives the grant. Empty if the source gives none.
  final List<Contractor> contractors;

  final Period period;

  /// The code of a [WorkSource].
  final String source;
}

class Contractor {
  Contractor.fromJson(Json json)
    : name = json['name']! as String,
      scheme = json['scheme']! as String,
      code = json['code']! as String;

  /// [scheme] is the register of the [code]. Both are empty if it is not known.
  final String name, scheme, code;
}

class Amount {
  Amount.fromJson(Json json)
    : kind = json['kind']! as String,
      value = json['value']! as String,
      currency = json['currency']! as String,
      withTax = json['with_tax'] as bool?;

  /// The code of an [AmountKind].
  final String kind;

  /// The exact number.
  final String value;

  final String currency;

  /// Null if the source does not say.
  final bool? withTax;
}
