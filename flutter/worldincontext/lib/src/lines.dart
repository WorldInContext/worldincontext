import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'icons.dart';
import 'json.dart';
import 'languages.dart';

/// The lines of the application: what a reader enters first. The API says what each one has.
///
/// The names are the codes of the API, and those of the folders of the code.
enum Line {
  geography(Icons.public, Color(0xFF0F766E), favourites: ['borders']),
  history(
    Icons.history_edu,
    Color(0xFF9A3412),
    favourites: ['event:fight', 'event:war'],
  ),
  politics(
    AppIcons.power,
    Color(0xFF4338CA),
    favourites: ['elections', 'institutions'],
  ),
  economy(
    AppIcons.economy,
    Color(0xFFA16207),
    favourites: ['indicator', 'companies'],
  ),
  society(
    AppIcons.society,
    Color(0xFFBE185D),
    favourites: ['indicator', 'event:epidemic'],
  ),
  nature(
    AppIcons.environment,
    Color(0xFF15803D),
    favourites: ['event:earthquake', 'indicator'],
  ),
  networks(
    Icons.hub_outlined,
    Color(0xFF0369A1),
    favourites: ['infrastructure:power-plants', 'infrastructure:roads'],
  ),
  culture(
    AppIcons.heritage,
    Color(0xFF7E22CE),
    favourites: ['heritage:world-heritage'],
  );

  const Line(this.icon, this.color, {required this.favourites});

  String get title => switch (this) {
    geography => texts.lineGeography,
    history => texts.lineHistory,
    politics => texts.linePolitics,
    economy => texts.lineEconomy,
    society => texts.lineSociety,
    nature => texts.lineNature,
    networks => texts.lineNetworks,
    culture => texts.lineCulture,
  };

  final IconData icon;

  /// Of its marks, on any theme.
  final Color color;

  /// The codes of the topics shown when the line is entered: the first one that is known. No code of
  /// an indicator is written here: `indicator` is the first one that the line has.
  final List<String> favourites;

  /// [color], changed as little as needed to be seen on the panels.
  Color ink(BuildContext context) =>
      readableOn([ThemeTokens.of(context).palette.surface], color);
}

/// How a topic is looked at.
enum TopicKind {
  /// The colour of the territories: one at a time.
  colour,

  /// Above the colour, with the others.
  layer,

  /// In place of the map.
  page,

  /// Only in the profile of each country.
  profile;

  String get label => switch (this) {
    colour => texts.topicColour,
    layer => texts.topicLayer,
    page => texts.topicPage,
    profile => texts.topicProfile,
  };
}

/// A subject that can be looked at.
class Topic {
  const Topic({
    required this.code,
    required this._name,
    required this._sector,
    required this.line,
    this.isKnown = true,
  });

  Topic.fromJson(Json json)
    : code = json['code']! as String,
      _name = json['name']! as String,
      _sector = json['sector']! as String,
      // A line added to the API since this version stays reachable.
      line = Line.values.asNameMap()[json['line']] ?? Line.society,
      isKnown = json['is_known']! as bool;

  final String code;
  final String _sector;
  String get sector => named(_sector);
  final String _name;
  String get name => named(_name);
  final Line line;

  /// False if the API has nothing about it yet.
  final bool isKnown;

  /// What is before `:` in the code, and what is after it. Empty if there is no `:`.
  String get family => code.split(':').first;
  String get key => code.contains(':') ? code.split(':').last : '';

  TopicKind get kind => switch (family) {
    'indicator' ||
    'elections' ||
    'referendums' ||
    'borders' => TopicKind.colour,
    'ballots' || 'declarations' => TopicKind.page,
    'event' when key == 'news' => TopicKind.page,
    'event' ||
    'infrastructure' ||
    'heritage' ||
    'people' ||
    'creations' ||
    'companies' ||
    'institutions' ||
    'public-works' ||
    'public-purchases' ||
    'public-grants' => TopicKind.layer,
    _ => TopicKind.profile,
  };

  IconData get icon =>
      switch (family) {
        'event' => AppIcons.ofEvent(key),
        'infrastructure' => AppIcons.ofInfrastructure(key),
        'people' || 'creations' => AppIcons.ofPeople(key),
        'elections' || 'referendums' => AppIcons.elections,
        'laws' => AppIcons.laws,
        'links' => AppIcons.ofTheme(name),
        'public-works' => AppIcons.works,
        'institutions' => AppIcons.power,
        _ => null,
      } ??
      AppIcons.ofSector(sector) ??
      line.icon;
}

/// By sector, in their order.
Map<String, List<Topic>> bySector(Iterable<Topic> topics) {
  final sectors = <String, List<Topic>>{};
  for (final topic in topics) {
    sectors.putIfAbsent(topic.sector, () => []).add(topic);
  }
  return sectors;
}
