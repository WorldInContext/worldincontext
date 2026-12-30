import 'package:material_ui/material_ui.dart';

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

  // The themes.
  static const elections = IconData(0xe004, fontFamily: _family);
  static const laws = IconData(0xe008, fontFamily: _family);
  static const publicMoney = IconData(0xe00c, fontFamily: _family);
  static const relations = IconData(0xe00d, fontFamily: _family);
  static const migrations = IconData(0xe00a, fontFamily: _family);
  static const society = IconData(0xe010, fontFamily: _family);
  static const resources = IconData(0xe00e, fontFamily: _family);
  static const environment = IconData(0xe005, fontFamily: _family);

  // The logo, in one colour.
  static const logo = IconData(0xe009, fontFamily: _family);

  /// For the code of a category of events. Null for one that has no icon yet.
  static IconData? ofEvent(String kind) => switch (kind) {
    'fight' || 'fighting' => battle,
    'war' || 'conflict' => conflict,
    'treaty' => treaty,
    'revolution' => revolution,
    'epidemic' => epidemic,
    'earthquake' => earthquake,
    'eruption' || 'volcanic-accident' => volcano,
    _ => null,
  };

  /// For the code of a kind of infrastructures.
  static IconData ofInfrastructure(String kind) => switch (kind) {
    'roads' => Icons.route,
    'railways' => Icons.train,
    'ports' => Icons.anchor,
    'airports' => Icons.flight,
    'power-plants' => Icons.bolt,
    'submarine-cables' => Icons.cable,
    _ => Icons.place_outlined,
  };
}
