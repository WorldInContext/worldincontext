import 'dart:convert';
import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:worldincontext/src/languages.dart';

Map<String, Object?> textsOf(Language language) =>
    jsonDecode(File('lib/src/l10n/app_${language.code}.arb').readAsStringSync())
        as Map<String, Object?>;

/// The names between braces, such as `service` in `Continue with {service}`. Not the choices of a
/// text, such as `city{City}`.
Set<String?> placeholders(Object? text) => {
  for (final match in RegExp(r'(?<!\w)\{(\w+)[,}]').allMatches('$text'))
    match[1],
};

void main() {
  tearDown(() => LanguageController(offered: const [Language.french]));

  Language first({String? saved, List<Locale> system = const []}) {
    LanguageController(offered: Language.values, saved: saved, system: system);
    return language;
  }

  test('the language is the one saved, then the one of the system', () {
    const french = Locale('fr', 'CA'), german = Locale('de');
    expect(first(saved: 'en', system: [french]), Language.english);
    expect(first(system: [german, french]), Language.french);
    expect(first(system: [german]), Language.english);
    expect(first(saved: 'xx', system: [french]), Language.french);
  });

  test('a language that is not offered is never used', () {
    LanguageController(
      offered: const [Language.french],
      saved: 'en',
      system: const [Locale('en')],
    );
    expect(language, Language.french);
  });

  test('a choice changes the texts and is saved once', () {
    final saved = <Language>[];
    LanguageController(
        offered: Language.values,
        saved: 'fr',
        onChanged: saved.add,
      )
      ..choose(Language.english)
      ..choose(Language.english);
    expect(texts.signOut, 'Sign out');
    expect(saved, [Language.english]);
  });

  test('the names of the database are translated, or stay in French', () {
    LanguageController(offered: const [Language.english]);
    names = const {
      'Santé': 'Health',
      'Élections régionales de {year}': 'Regional elections of {year}',
      'Une note.': 'A note.',
      'Une autre ?': 'Another one?',
    };
    expect(named('Santé'), 'Health');
    expect(original('Health'), 'Santé');
    expect(named('Élections régionales de 2021'), 'Regional elections of 2021');
    expect(named('Une note. Une autre ?'), 'A note. Another one?');
    // Half a note in each language would be worse.
    expect(named('Une note. Une inconnue.'), 'Une note. Une inconnue.');
    expect(named('Mon thème de 2021'), 'Mon thème de 2021');
    LanguageController(offered: const [Language.french]);
    expect(named('Santé'), 'Santé');
  });

  test('no text is written in the code', () {
    final accents = RegExp('[àâçéèêëîïôûùœÀÉÊ’]');
    final strings = RegExp(r"'(?:[^'\\]|\\.)*'");
    final found = [
      for (final file in Directory('lib').listSync(recursive: true))
        if (file is File &&
            file.path.endsWith('.dart') &&
            !file.path.contains('l10n') &&
            // Searches in the titles of the sources.
            !file.path.endsWith('config.dart'))
          for (final line in file.readAsLinesSync())
            if (!line.trimLeft().startsWith('//'))
              for (final text in strings.allMatches(line))
                if (accents.hasMatch(text[0]!)) text[0]!,
    ];
    // The name of a language, a name of the database, and the dates that it gives in French.
    final known = RegExp("^'Français'|^'Élections'|années |siècle|millénaire");
    expect(
      found.where((text) => !known.hasMatch(text)),
      isEmpty,
      reason: 'write it in lib/src/l10n',
    );
  });

  test('every text exists in every language, with the same placeholders', () {
    final english = textsOf(Language.english);
    for (final language in Language.values) {
      final other = textsOf(language);
      for (final key in english.keys.where((key) => !key.startsWith('@'))) {
        expect(other, contains(key), reason: language.code);
        expect(
          placeholders(other[key]),
          placeholders(english[key]),
          reason: key,
        );
      }
      expect(
        other.keys.where((key) => !english.containsKey(key)),
        isEmpty,
        reason: language.code,
      );
    }
  });
}
