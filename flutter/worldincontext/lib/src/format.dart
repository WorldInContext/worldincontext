import 'package:intl/intl.dart';

import 'api.dart';

/// `1er janvier 1980`.
String formatDay(DateTime day) =>
    '${day.day == 1 ? '1er' : day.day} ${DateFormat('MMMM y', 'fr').format(day)}';

/// Groups the digits of a number without converting it, so it stays exact.
String formatNumber(String number) {
  final match = RegExp(r'^(-?)(\d+)(?:\.(\d+))?$').firstMatch(number);
  if (match == null) return number;
  final whole = match[2]!.replaceAllMapped(
    RegExp(r'\d(?=(\d{3})+$)'),
    (digit) => '${digit[0]}\u00A0',
  );
  return [
    if (match[1]!.isNotEmpty) '\u2212',
    whole,
    if (match[3] case final decimals?) ',$decimals',
  ].join();
}

/// Rounds a number to at most [decimals], without converting it.
String roundNumber(String number, int? decimals) {
  final match = RegExp(r'^(-?)(\d+)\.(\d+)$').firstMatch(number);
  if (match == null || decimals == null || match[3]!.length <= decimals) {
    return number;
  }
  final kept = BigInt.parse(match[2]! + match[3]!.substring(0, decimals));
  final up = match[3]!.codeUnitAt(decimals) >= '5'.codeUnitAt(0);
  final digits = '${up ? kept + BigInt.one : kept}'.padLeft(decimals + 1, '0');
  final whole = digits.substring(0, digits.length - decimals);
  final sign = RegExp('^0+\$').hasMatch(digits) ? '' : match[1]!;
  return decimals == 0
      ? '$sign$whole'
      : '$sign$whole.${digits.substring(whole.length)}';
}

/// `67,6 M`, for a place where the exact number does not fit. Small ones stay exact.
String formatShort(num number) => number.abs() < 10000
    ? formatNumber(_plain(number))
    : NumberFormat.compact(locale: 'fr').format(number);

String _plain(num number) => '$number'.replaceFirst(RegExp(r'\.0$'), '');

/// `1er janvier 1980`, `année 1980`, or both ends when they are not that simple.
String formatPeriod(Period period) {
  final Period(:from, :to) = period;
  if (from.precision == 'day' && to.precision == 'day') {
    final start = from.earliest!;
    final end = to.earliest!.subtract(const Duration(days: 1));
    if (end == start) return formatDay(start);
    if (start == DateTime.utc(start.year) &&
        to.earliest == DateTime.utc(start.year + 1)) {
      return 'année ${start.year}';
    }
    return 'du ${formatDay(start)} au ${formatDay(end)}';
  }
  return 'début : ${_bound(from)}, fin : ${_bound(to)}';
}

String _bound(Bound bound) {
  if (bound.precision == 'open') return 'aucune';
  final Bound(:earliest, :latest) = bound;
  if (earliest == null || latest == null) return 'inconnue';
  return earliest == latest
      ? formatDay(earliest)
      : 'entre le ${formatDay(earliest)} et le ${formatDay(latest)}';
}

/// `depuis le 14 mai 2017`, `du 8 janvier 1959 au 14 avril 1962`, `de 2014 à 2020`.
String formatTerm(Period period) {
  final Period(:from, :to) = period;
  final still = to.precision == 'open';
  final start = switch (from) {
    Bound(precision: 'day', :final earliest?) =>
      '${still ? 'depuis le' : 'du'} ${formatDay(earliest)}',
    Bound(precision: 'open' || 'unknown') => 'd’une date inconnue',
    _ => '${still ? 'depuis' : 'de'} ${_roughly(from)}',
  };
  final end = switch (to) {
    Bound(precision: 'open') => null,
    Bound(precision: 'unknown') => 'à une date inconnue',
    Bound(precision: 'day', :final earliest?) => 'au ${formatDay(earliest)}',
    // Only the latest possible day means something to a reader.
    Bound(precision: 'approximate', :final latest?) =>
      'à une date inconnue, au plus tard le ${formatDay(latest)}',
    _ => 'à ${_roughly(to)}',
  };
  return [start, ?end].join(' ');
}

/// `mai 2014`, `2014`, or both ends of a wider period.
String _roughly(Bound bound) => switch (bound) {
  Bound(precision: 'month', :final earliest?) => DateFormat(
    'MMMM y',
    'fr',
  ).format(earliest),
  Bound(precision: 'year', :final earliest?) => '${earliest.year}',
  Bound(:final earliest?, :final latest?) =>
    '${earliest.year}\u2013${latest.year}',
  _ => 'une date inconnue',
};

String formatNames(Names names) => names.known.isEmpty
    ? 'Territoire sans nom connu'
    : names.known.join(' ou ');

/// `Nom en anglais`, or null for a name in French.
String? nameLanguageNote(Names names) => switch (names.language) {
  null => null,
  'en' => 'Nom en anglais',
  'de' => 'Nom en allemand',
  'es' => 'Nom en espagnol',
  'it' => 'Nom en italien',
  final code => 'Nom dans une autre langue ($code)',
};

/// A citation without its web address, which is given apart.
String shortCitation(String citation) => citation
    .replaceAll(_address, '')
    .replaceAll(RegExp(r'\s+'), ' ')
    .replaceAll(RegExp(r'[\s,;]+$'), '')
    .trim();

/// The first web page of a citation.
Uri? citationLink(String citation) =>
    switch (RegExp(r'https?://[^\s,;)]+').stringMatch(citation)) {
      null => null,
      final address => Uri.tryParse(address),
    };

final _address = RegExp(r',?\s*https?://[^\s,;)]+');

/// The words of the API, in French. A new one is shown as it is.
String coverageLabel(String status) => switch (status) {
  'available' => 'Disponible',
  'partial' => 'Partiel',
  'stale' => 'Périmé',
  'collecting' => 'Collecte en cours',
  'identified' => 'Source identifiée',
  'unavailable' => 'Aucune donnée',
  _ => status,
};

String figureStatusLabel(String status) => switch (status) {
  'reported' => 'Publié',
  'provisional' => 'Provisoire',
  'estimated' => 'Estimé',
  'forecast' => 'Prévision',
  'missing' => 'Donnée manquante',
  'not_applicable' => 'Sans objet',
  'not_collected' => 'Non collecté',
  'suppressed' => 'Non diffusé par la source',
  _ => status,
};

String roleLabel(String role) => switch (role) {
  'reference' => 'Référence',
  'enrichment' => 'Complément',
  'validation' => 'Vérification',
  _ => role,
};

String authorityLabel(String? authority) => switch (authority) {
  'official' => 'Source officielle',
  'international' => 'Organisme international',
  'community' => 'Recherche ou projet collaboratif',
  null => 'Source non classée',
  _ => authority,
};

/// `271 336,50 € HT`. The cents are left out when there are none.
String formatAmount(Amount amount) {
  final number = formatNumber(amount.value.replaceFirst(RegExp(r'\.0+$'), ''));
  final currency = switch (amount.currency) {
    'EUR' => '€',
    'USD' => r'$ US',
    final code => code,
  };
  final tax = switch (amount.withTax) {
    true => ' TTC',
    false => ' HT',
    null => '',
  };
  return '$number\u00A0$currency$tax';
}

/// `1 lieu`, `2 lieux`.
String formatCount(int count, String one, String many) =>
    '${formatNumber('$count')} ${count < 2 ? one : many}';

String formatPlace(WorkPlace place) => place.name.isEmpty
    ? '${placeLevelLabel(place.level)} ${place.code}'
    : place.name;

String placeLevelLabel(String level) => switch (level) {
  'address' => 'Adresse',
  'municipality' => 'Commune',
  'department' => 'Département',
  'region' => 'Région',
  'country' => 'Pays',
  _ => level,
};
