import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:worldincontext/src/api.dart';
import 'package:worldincontext/src/format.dart';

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
    'is_earlier': false,
  });
}

(String, String, String) day(String day) => (day, day, 'day');

void main() {
  setUpAll(() => initializeDateFormatting('fr'));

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
