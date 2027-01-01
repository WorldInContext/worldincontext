import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';

import 'src/account_appearance.dart';
import 'src/api.dart';
import 'src/app.dart';
import 'src/config.dart';
import 'src/languages.dart';
import 'src/provider_sign_in.dart';
import 'src/token_store.dart';
import 'src/world_controller.dart';

const _themeKey = 'theme';
const _languageKey = 'language';
const _signInKey = 'pending_sign_in';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // Read first: the router of Flutter then cleans the address.
  final link = EmailLink.parse(Uri.base);
  final preferences = SharedPreferencesAsync();
  final themeController = ThemeController(
    themes: themes,
    settings: await _savedTheme(
      preferences,
    ), // before the first frame, so it does not flash
    onChanged: (settings) =>
        preferences.setString(_themeKey, jsonEncode(settings.toJson())),
  );
  final languages = LanguageController(
    offered: hasEnglish ? Language.values : const [Language.french],
    saved: await _savedLanguage(preferences),
    system: PlatformDispatcher.instance.locales,
    onChanged: (language) => preferences.setString(_languageKey, language.code),
  );
  final url = Uri.parse(apiUrl);
  final session = ApiSession(ApiClient(url), store: deviceTokenStore());
  await session.restore();
  AccountAppearance(session, themeController);
  final providers = kIsWeb ? _providers(session, preferences) : null;
  await providers?.comeBack(Uri.base);
  final world = WorldController(WorldApi(ApiClient(url, session: session)));
  runApp(
    WorldApp(
      themes: themeController,
      languages: languages,
      session: session,
      world: world,
      providers: providers,
      link: link,
      view: providers?.view,
      site: kIsWeb
          ? Uri.base.withoutQuery()
          : appUrl.isEmpty
          ? null
          : Uri.parse(appUrl),
    ),
  );
}

/// Only in a browser: the other systems need an address of their own to come back to.
ProviderSignIn _providers(
  ApiSession session,
  SharedPreferencesAsync preferences,
) => ProviderSignIn(
  session: session,
  read: () => preferences.getString(_signInKey),
  write: (value) => value == null
      ? preferences.remove(_signInKey)
      : preferences.setString(_signInKey, value),
  open: (page) => launchUrl(page, webOnlyWindowName: '_self'),
);

Future<String?> _savedLanguage(SharedPreferencesAsync preferences) async {
  try {
    return await preferences.getString(_languageKey);
  } on Object catch (error) {
    debugPrint('The saved language cannot be read: $error');
    return null;
  }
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
