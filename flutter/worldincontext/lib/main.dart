import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'src/api.dart';
import 'src/app.dart';
import 'src/config.dart';
import 'src/world_controller.dart';

const _themeKey = 'theme';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final preferences = SharedPreferencesAsync();
  final themeController = ThemeController(
    themes: themes,
    settings: await _savedTheme(
      preferences,
    ), // before the first frame, so it does not flash
    onChanged: (settings) =>
        preferences.setString(_themeKey, jsonEncode(settings.toJson())),
  );
  final world = WorldController(
    WorldApi(ApiClient(Uri.parse(apiUrl))),
    day: DateTime.utc(bookmarks.last),
  );
  runApp(WorldApp(themes: themeController, world: world));
  await world.start();
}

Future<ThemeSettings> _savedTheme(SharedPreferencesAsync preferences) async {
  try {
    final saved = await preferences.getString(_themeKey);
    if (saved != null) {
      return ThemeSettings.fromJson(jsonDecode(saved) as Map<String, Object?>);
    }
  } on Object catch (error) {
    debugPrint('The saved theme cannot be read: $error');
  }
  return const ThemeSettings();
}
