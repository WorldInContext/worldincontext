import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';

import 'api.dart';
import 'languages.dart';

/// The address of the Rust API, chosen when the application is built:
/// `--dart-define=API_URL=https://…`.
const apiUrl = String.fromEnvironment(
  'API_URL',
  defaultValue: 'http://127.0.0.1:8080',
);

/// The address of the web version, for the links that the other versions share:
/// `--dart-define=APP_URL=https://…`. They share nothing without it.
const appUrl = String.fromEnvironment('APP_URL');

/// Offers English too. Off until every screen is translated: `--dart-define=ENGLISH=true`.
const hasEnglish = bool.fromEnvironment('ENGLISH');

/// Shortcuts offered when the borders cover them, besides the years with profiles.
const landmarks = [1, 500, 1000, 1500, 1800, 1900];

/// The themes offered. Add one here, and nothing else has to change.
final themes = [
  WorkspaceThemes.atlas,
  WorkspaceThemes.aurora,
  WorkspaceThemes.sepia,
  WorkspaceThemes.mono,
];

/// Searches offered in the titles of the works, contracts and grants, with commas between alternatives.
/// The titles of the works are in the language of their country: French, German or English.
Map<WorkNature, List<({String label, String search})>> get workSearches => {
  WorkNature.works: _worksSearches,
  WorkNature.purchases: [
    (label: texts.findCanteens, search: 'restauration, denrées, repas'),
    (label: texts.findComputing, search: 'informatique, logiciel, numérique'),
    (label: texts.findWaste, search: 'déchets, ordures'),
    (
      label: texts.findAdvice,
      search: 'conseil, assistance à maîtrise d’ouvrage',
    ),
  ],
  WorkNature.grants: [
    (label: texts.findSport, search: 'sport, football, rugby, athlétisme'),
    (label: texts.findCulture, search: 'culture, théâtre, musique, festival'),
    (label: texts.findHousing, search: 'hébergement, logement'),
    (label: texts.findWomen, search: 'femme, violences conjugales'),
  ],
};
List<({String label, String search})> get _worksSearches => [
  (
    label: texts.findRoundabouts,
    search: 'rond-point, giratoire, kreisverkehr, roundabout',
  ),
  (label: texts.findRoads, search: 'voirie, chaussée, route, straßen, highway'),
  (label: texts.findCycling, search: 'cyclable, radweg, bike, bicycle'),
  (label: texts.findSchools, search: 'école, groupe scolaire, schule, school'),
];
