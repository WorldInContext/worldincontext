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

/// The range of the time cursor.
const firstYear = 1950;

/// The years of the demonstration data. The API does not say yet which dates have data.
const bookmarks = [1980, 2020];

/// The themes offered. Add one here, and nothing else has to change.
final themes = [
  WorkspaceThemes.atlas,
  WorkspaceThemes.aurora,
  WorkspaceThemes.sepia.copyWith(label: 'Sépia'),
  WorkspaceThemes.mono.copyWith(label: 'Contrasté'),
];
