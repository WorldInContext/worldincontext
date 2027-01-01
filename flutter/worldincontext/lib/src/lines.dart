import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'icons.dart';
import 'json.dart';

/// The lines of the application: what a reader enters first. The API says what each one has.
///
/// The names are the codes of the API, and those of the folders of the code.
enum Line {
  geography(
    'Géographie',
    Icons.public,
    Color(0xFF0F766E),
    favourites: ['borders'],
  ),
  history(
    'Histoire',
    Icons.history_edu,
    Color(0xFF9A3412),
    favourites: ['event:fight', 'event:war'],
  ),
  politics(
    'Politique',
    AppIcons.power,
    Color(0xFF4338CA),
    favourites: ['elections', 'institutions'],
  ),
  economy(
    'Économie',
    AppIcons.economy,
    Color(0xFFA16207),
    favourites: ['indicator', 'companies'],
  ),
  society(
    'Société',
    AppIcons.society,
    Color(0xFFBE185D),
    favourites: ['indicator', 'event:epidemic'],
  ),
  nature(
    'Nature',
    AppIcons.environment,
    Color(0xFF15803D),
    favourites: ['event:earthquake', 'indicator'],
  ),
  networks(
    'Réseaux',
    Icons.hub_outlined,
    Color(0xFF0369A1),
    favourites: ['infrastructure:power-plants', 'infrastructure:roads'],
  ),
  culture(
    'Culture et médias',
    AppIcons.heritage,
    Color(0xFF7E22CE),
    favourites: ['heritage:world-heritage'],
  );

  const Line(this.title, this.icon, this.color, {required this.favourites});

  final String title;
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
  colour('Couleur des territoires'),

  /// Above the colour, with the others.
  layer('Repères ou tracés'),

  /// In place of the map.
  page('Page à part'),

  /// Only in the profile of each country.
  profile('Dans la fiche de chaque pays');

  const TopicKind(this.label);

  final String label;
}

/// A subject that can be looked at.
class Topic {
  const Topic({
    required this.code,
    required this.name,
    required this.sector,
    required this.line,
    this.isKnown = true,
  });

  Topic.fromJson(Json json)
    : code = json['code']! as String,
      name = json['name']! as String,
      sector = json['sector']! as String,
      // A line added to the API since this version stays reachable.
      line = Line.values.asNameMap()[json['line']] ?? Line.society,
      isKnown = json['is_known']! as bool;

  final String code, name, sector;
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
