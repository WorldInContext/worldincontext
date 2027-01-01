import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'languages.dart';

/// The icons drawn for this application. Like any icon, they take the colour of their theme.
///
/// They are made in `design/icons`, whose README says how to add one.
abstract final class AppIcons {
  static const _family = 'WorldInContextIcons';

  // The marks of the map.
  static const battle = IconData(0xe001, fontFamily: _family);
  static const conflict = IconData(0xe003, fontFamily: _family);
  static const treaty = IconData(0xe011, fontFamily: _family);
  static const revolution = IconData(0xe00f, fontFamily: _family);
  static const epidemic = IconData(0xe006, fontFamily: _family);
  static const flood = IconData(0xe007, fontFamily: _family);
  static const power = IconData(0xe00b, fontFamily: _family);
  static const works = IconData(0xe012, fontFamily: _family);
  static const earthquake = IconData(0xe013, fontFamily: _family);
  static const volcano = IconData(0xe014, fontFamily: _family);
  static const company = IconData(0xe002, fontFamily: _family);

  static const heritage = Icons.castle_outlined;
  static const person = Icons.person_outline;
  static const invention = Icons.lightbulb_outline;

  // The themes.
  static const elections = IconData(0xe004, fontFamily: _family);
  static const laws = IconData(0xe008, fontFamily: _family);
  static const publicMoney = IconData(0xe00c, fontFamily: _family);
  static const relations = IconData(0xe00d, fontFamily: _family);
  static const migrations = IconData(0xe00a, fontFamily: _family);
  static const society = IconData(0xe010, fontFamily: _family);
  static const resources = IconData(0xe00e, fontFamily: _family);
  static const environment = IconData(0xe005, fontFamily: _family);
  static const economy = IconData(0xe017, fontFamily: _family);
  static const climate = IconData(0xe016, fontFamily: _family);
  static const health = IconData(0xe01a, fontFamily: _family);
  static const security = IconData(0xe01d, fontFamily: _family);
  static const languages = IconData(0xe01b, fontFamily: _family);
  static const agriculture = IconData(0xe015, fontFamily: _family);
  static const employment = IconData(0xe019, fontFamily: _family);
  static const education = IconData(0xe018, fontFamily: _family);
  static const sanctions = IconData(0xe01c, fontFamily: _family);
  static const trade = IconData(0xe01e, fontFamily: _family);
  static const news = Icons.newspaper;
  static const fortune = Icons.diamond_outlined;

  // The logo, in one colour.
  static const logo = IconData(0xe009, fontFamily: _family);

  /// For the name of a theme of the indicators or of the links between countries. Null for one
  /// that has no icon: an administrator can write any name.
  static IconData? ofTheme(String name) => switch (foldText(original(name))) {
    'population' => society,
    'economie et niveau de vie' => economy,
    'argent public' => publicMoney,
    'emploi' => employment,
    'sante' => health,
    'education' => education,
    'securite' => security,
    'libertes et institutions' => power,
    'langues' => languages,
    'climat' => climate,
    'environnement' => environment,
    'agriculture et eau' => agriculture,
    'energie et mines' => resources,
    'alliances' => relations,
    'sanctions' => sanctions,
    'commerce' => trade,
    'migrations' => migrations,
    'aide' => publicMoney,
    'fortunes' => fortune,
    'transports et reseaux' => Icons.route,
    'tourisme' || 'voyages' => Icons.luggage_outlined,
    'medias' => news,
    _ => null,
  };

  /// For the name of a sector of the progress: a theme, or a part of the application.
  static IconData? ofSector(String name) =>
      ofTheme(name) ??
      switch (foldText(original(name))) {
        'territoire' => Icons.public,
        'vie politique' => power,
        'entreprises' => company,
        'risques naturels' => volcano,
        'relations entre pays' => relations,
        'histoire et evenements' => Icons.history_edu,
        'culture et patrimoine' => heritage,
        'personnalites' => person,
        _ => null,
      };

  /// For the code of a category of events. Null for one that has no icon yet.
  static IconData? ofEvent(String kind) => switch (kind) {
    'fight' || 'fighting' => battle,
    'war' || 'conflict' => conflict,
    'treaty' => treaty,
    'revolution' => revolution,
    'epidemic' => epidemic,
    'news' => news,
    'invention' => invention,
    'earthquake' => earthquake,
    'eruption' || 'volcanic-accident' => volcano,
    _ => null,
  };

  /// For the code of a domain of known people.
  static IconData ofPeople(String domain) => switch (domain) {
    'sciences' => Icons.science_outlined,
    'arts' => Icons.palette_outlined,
    'music' => Icons.music_note,
    'letters' => Icons.menu_book,
    'stage' => Icons.theater_comedy_outlined,
    _ => person,
  };

  /// For the code of a kind of infrastructures.
  static IconData ofInfrastructure(String kind) => switch (kind) {
    'roads' => Icons.route,
    'railways' => Icons.train,
    'stations' => Icons.subway,
    'ports' => Icons.anchor,
    'airports' => Icons.flight,
    'power-plants' => Icons.bolt,
    'submarine-cables' => Icons.cable,
    'museums' => Icons.museum_outlined,
    'monuments' => Icons.castle_outlined,
    'national-parks' => Icons.park_outlined,
    _ => Icons.place_outlined,
  };
}
