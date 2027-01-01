import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:worldincontext/src/api.dart';
import 'package:worldincontext/src/format.dart';
import 'package:worldincontext/src/languages.dart';

Period period((String?, String?, String) from, (String?, String?, String) to) {
  Map<String, Object?> bound((String?, String?, String) values) => {
    'earliest': values.$1,
    'latest': values.$2,
    'precision': values.$3,
  };
  return Period.fromJson({
    'from': bound(from),
    'to': bound(to),
    'certainly_valid': true,
  });
}

(String, String, String) day(String day) => (day, day, 'day');

void main() {
  setUpAll(() => initializeDateFormatting('fr'));

  test('large figures keep three digits, and small ones their decimals', () {
    expect(formatLarge(30769700000000), '30\u00A0770\u00A0Md');
    expect(formatLarge(1463865525), '1,46\u00A0Md');
    expect(formatLarge(53731387), '53,7\u00A0M');
    expect(formatLarge(-2585956), '\u22122,59\u00A0M');
    expect(formatLarge(999999), '999\u00A0999');
    expect(formatLarge(5.432, decimals: 1), '5,4');
    expect(formatLarge(0), '0');
  });

  test('numbers stay exact', () {
    expect(formatNumber('53731387'), '53\u00A0731\u00A0387');
    expect(formatNumber('100'), '100');
    expect(formatNumber('-1234.500'), '\u22121\u00A0234,500');
    expect(
      formatNumber('12345678901234567890'),
      '12\u00A0345\u00A0678\u00A0901\u00A0234\u00A0567\u00A0890',
    );
    expect(formatNumber('1e6'), '1e6');
  });

  test('times in office are written as people say them', () {
    const open = (null, null, 'open');
    final cases = {
      period(day('2017-05-14'), open): 'depuis le 14 mai 2017',
      period(day('1959-01-08'), day('1962-04-14')):
          'du 8 janvier 1959 au 14 avril 1962',
      period(
        ('2014-01-01', '2014-12-31', 'year'),
        ('2020-05-01', '2020-05-31', 'month'),
      ): 'de 2014 à mai 2020',
      period(('2010-01-01', '2019-12-31', 'decade'), open):
          'depuis 2010\u20132019',
      period(day('2001-03-18'), ('2001-03-19', '2008-03-16', 'approximate')):
          'du 18 mars 2001 à une date inconnue, au plus tard le 16 mars 2008',
      period((null, null, 'unknown'), day('1980-01-01')):
          'd’une date inconnue au 1er janvier 1980',
    };
    for (final MapEntry(:key, :value) in cases.entries) {
      expect(formatTerm(key), value);
    }
  });

  test('periods are written as people say them', () {
    expect(
      formatPeriod(period(day('1980-01-01'), day('1980-01-02'))),
      '1er janvier 1980',
    );
    expect(
      formatPeriod(period(day('1980-01-01'), day('1981-01-01'))),
      'année 1980',
    );
    expect(
      formatPeriod(period(day('1980-03-02'), day('1980-04-01'))),
      'du 2 mars 1980 au 31 mars 1980',
    );
    expect(
      formatPeriod(
        period(('1980-01-01', '1980-12-31', 'year'), (null, null, 'open')),
      ),
      'début : entre le 1er janvier 1980 et le 31 décembre 1980, fin : aucune',
    );
    expect(
      formatPeriod(period((null, null, 'unknown'), day('1980-01-01'))),
      'début : inconnue, fin : 1er janvier 1980',
    );
  });

  test('the time of an event is written with what is known', () {
    const open = (null, null, 'open');
    const unknown = (null, null, 'unknown');
    const start = ('1918-01-01', '1918-12-31', 'year');
    final cases = {
      period(start, ('1918-01-02', '1919-01-01', 'approximate')): 'en 1918',
      period(start, ('1920-01-02', '1921-01-01', 'approximate')):
          'de 1918 à 1920',
      period(start, open): 'depuis 1918',
      period(start, unknown): 'à partir de 1918',
      period(unknown, ('1920-01-02', '1921-01-01', 'approximate')):
          'jusqu’en 1920',
      period(unknown, unknown): 'dates inconnues',
      period(day('1919-06-28'), day('1919-06-29')): '28 juin 1919',
    };
    for (final MapEntry(:key, :value) in cases.entries) {
      expect(formatEventPeriod(key), value);
    }
  });

  group('in English', () {
    setUpAll(() => initializeDateFormatting('en'));
    setUp(() => LanguageController(offered: [Language.english]));
    tearDown(() => LanguageController(offered: const [Language.french]));

    test('the dates in French words are translated', () {
      const cases = {
        '1163': '1163',
        '447 av. J.-C.': '447 BC',
        'années 1850': 'the 1850s',
        'XIIe siècle': '12th century',
        'Ier siècle av. J.-C.': '1st century BC',
        'IIe millénaire av. J.-C.': '2nd millennium BC',
        'vers 12 000 av. J.-C.': 'around 12,000 BC',
        'sous Louis XIV': 'sous Louis XIV',
      };
      expect(cases.keys.map(formatWrittenDate), cases.values);
    });

    test('numbers and ranks follow the language', () {
      expect(formatNumber('-1234567.50'), '\u22121,234,567.50');
      expect(formatLarge(30769700000000), '30,770\u00A0bn');
      expect(formatShort(1200000), '1.2M');
      expect(formatVoteShare(0.5467), '54.67%');
      expect(
        [
          for (final rank in [1, 2, 3, 4, 11, 12, 13, 21, 112])
            formatRank(rank),
        ],
        ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '112th'],
      );
      expect(counted(0, texts.deaths), '0 deaths');
      expect(counted(1, texts.deaths), '1 death');
      expect(counted(35000, texts.deaths), '35,000 deaths');
    });

    test('periods follow the language', () {
      const open = (null, null, 'open');
      expect(
        formatPeriod(period(day('1980-01-01'), day('1980-04-01'))),
        'from 1 January 1980 to 31 March 1980',
      );
      expect(formatTerm(period(day('2017-05-14'), open)), 'since 14 May 2017');
      expect(
        formatTerm(
          period(
            ('2014-01-01', '2014-12-31', 'year'),
            ('2020-05-01', '2020-05-31', 'month'),
          ),
        ),
        'from 2014 to May 2020',
      );
    });

    test('a name in French is said to be', () {
      expect(nameLanguageNote(const Names(['France'])), isNull);
      expect(
        nameLanguageNote(const Names(['Bretagne'], language: 'fr')),
        'Name in French',
      );
    });
  });

  test('zero is singular in French', () {
    expect(counted(0, texts.deaths), '0 mort');
    expect(counted(2000, texts.deaths), '2\u00A0000 morts');
  });

  test('a number is rounded without being converted', () {
    for (final (number, decimals, expected) in [
      ('82.26', 1, '82.3'),
      ('82.26', null, '82.26'),
      ('82.2', 3, '82.2'),
      ('82', 1, '82'),
      ('9.96', 1, '10.0'),
      ('0.05', 1, '0.1'),
      ('-0.04', 1, '0.0'),
      ('-1.25', 1, '-1.3'),
      ('1.5', 0, '2'),
      ('12345678901234567890.15', 1, '12345678901234567890.2'),
    ]) {
      expect(roundNumber(number, decimals), expected, reason: number);
    }
  });

  test('a limit is short, and exact when it is small', () {
    expect(formatShort(1200000), '1,2\u00A0M');
    expect(formatShort(110000), '110\u00A0k');
    expect(formatShort(2500), '2\u00A0500');
    expect(formatShort(-0.5), '\u22120,5');
    expect(formatShort(70.0), '70');
  });

  test('a citation is shortened, and its address kept apart', () {
    const citation =
        'Atlas 0.2, Some Lab, CC BY 4.0, https://doi.org/10.1/s4-0 (repaired)';
    expect(
      shortCitation(citation),
      'Atlas 0.2, Some Lab, CC BY 4.0 (repaired)',
    );
    expect(citationLink(citation), Uri.parse('https://doi.org/10.1/s4-0'));
    expect(shortCitation('Atlas, https://example.org/'), 'Atlas');
    expect(shortCitation('Drawn by hand'), 'Drawn by hand');
    expect(citationLink('Drawn by hand'), isNull);
  });
}
