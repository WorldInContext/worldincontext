import 'package:flutter/widgets.dart';

import 'l10n/app_texts.dart';

/// A language of the application. Its texts are in `l10n/app_<code>.arb`.
enum Language {
  /// Of the United Kingdom, for the order of the dates: most of the world puts the day first.
  english('en', 'English', Locale('en', 'GB')),

  french('fr', 'Français', Locale('fr'));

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

var _names = const <String, String>{};
var _originals = const <String, String>{};

/// What to show instead of the French texts of the database, such as the name of an indicator. Empty
/// in French. The classes that read the answers of the API already use it.
set names(Map<String, String> names) {
  _names = names;
  _originals = {
    for (final MapEntry(key: text, value: name) in names.entries) name: text,
  };
}

final _year = RegExp(r'\b\d{4}\b');
final _sentenceEnd = RegExp(r'(?<=[.!?]) ');

/// A [text] of the database in the language of the application. In French if nobody translated it.
///
/// The name of an election is translated whatever its year, and a note that puts several sentences
/// together is translated one by one, if they all are.
String named(String text) {
  if (_names.isEmpty || text.isEmpty) return text;
  if (_names[text] case final name?) return name;
  if (_year.stringMatch(text) case final year?) {
    final name = _names[text.replaceFirst(year, '{year}')];
    if (name != null) return name.replaceFirst('{year}', year);
  }
  final sentences = text.split(_sentenceEnd);
  if (sentences.length < 2) return text;
  final translated = [for (final one in sentences) ?_names[one]];
  return translated.length == sentences.length ? translated.join(' ') : text;
}

/// The French text that [named] gave this [name] for, which the icons are chosen by.
String original(String name) => _originals[name] ?? name;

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
    this.offered = Language.values,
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

  /// The language saved, or the first one of the system that is offered. Otherwise English,
  /// the default language.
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
    names = const {};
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
