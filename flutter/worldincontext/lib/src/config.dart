import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';

/// The address of the Rust API, chosen when the application is built:
/// `--dart-define=API_URL=https://…`.
const apiUrl = String.fromEnvironment(
  'API_URL',
  defaultValue: 'http://127.0.0.1:8080',
);

/// What the map is about. There is only one domain for now.
const domain = 'population';
const language = 'fr';

/// Shortcuts offered when the borders cover them, besides the years with profiles.
const landmarks = [1, 500, 1000, 1500, 1800, 1900];

/// The themes offered. Add one here, and nothing else has to change.
final themes = [
  WorkspaceThemes.atlas,
  WorkspaceThemes.aurora,
  WorkspaceThemes.sepia.copyWith(label: 'Sépia'),
  WorkspaceThemes.mono.copyWith(label: 'Contrasté'),
];

/// Searches offered in the titles of the public works, with commas between alternatives.
/// The titles are in the language of their country: French, German or English.
const workSearches = [
  (
    label: 'Ronds-points',
    search: 'rond-point, giratoire, kreisverkehr, roundabout',
  ),
  (label: 'Voirie', search: 'voirie, chaussée, route, straßen, highway'),
  (label: 'Pistes cyclables', search: 'cyclable, radweg, bike, bicycle'),
  (label: 'Écoles', search: 'école, groupe scolaire, schule, school'),
];
