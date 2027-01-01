import 'package:flutter/widgets.dart';

import 'l10n/app_texts.dart';

/// A language of the application. Its texts are in `l10n/app_<code>.arb`.
enum Language {
  french('fr', 'Français', Locale('fr')),

  /// Of the United Kingdom, for the order of the dates: most of the world puts the day first.
  english('en', 'English', Locale('en', 'GB'));

  const Language(this.code, this.label, this.locale);

  /// Also asked to the API, for the names.
  final String code;

  /// In the language itself, so that its readers find it.
  final String label;

  final Locale locale;

  static Language? of(String? code) =>
      values.where((language) => language.code == code).firstOrNull;
}

var _language = Language.french;
var _texts = lookupAppTexts(Language.french.locale);

/// The language of the application.
Language get language => _language;

/// The texts of the application, in its [language].
///
/// They need no context, so that the functions that write dates and figures can use them. The
/// application draws everything again when the language changes.
AppTexts get texts => _texts;

/// Changes the language of the application.
class LanguageController extends ChangeNotifier {
  LanguageController({
    this.offered = const [Language.french],
    String? saved,
    List<Locale> system = const [],
    this.onChanged,
  }) {
    _use(_first(saved, system));
  }

  /// What a reader can choose. There is no choice to show if it is the only one.
  final List<Language> offered;

  /// Saves the choice.
  final void Function(Language language)? onChanged;

  /// The language saved, or the first one of the system that is offered. Otherwise English, that
  /// more people read.
  Language _first(String? saved, List<Locale> system) {
    for (final code in [
      saved,
      for (final locale in system) locale.languageCode,
      Language.english.code,
    ]) {
      final found = Language.of(code);
      if (found != null && offered.contains(found)) return found;
    }
    return offered.first;
  }

  void choose(Language language) {
    if (language == _language) return;
    _use(language);
    onChanged?.call(language);
    notifyListeners();
  }

  void _use(Language language) {
    _language = language;
    _texts = lookupAppTexts(language.locale);
  }
}

/// Gives the languages to the screens, and draws again those that ask for them after a change.
class LanguageScope extends InheritedNotifier<LanguageController> {
  const LanguageScope({
    super.key,
    required LanguageController languages,
    required super.child,
  }) : super(notifier: languages);

  static LanguageController of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<LanguageScope>()!.notifier!;
}
