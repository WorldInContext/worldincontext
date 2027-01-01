import 'package:intl/intl.dart';

import 'api.dart';
import 'networks/infrastructures_api.dart';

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

/// Rounded for the reader, with its unit.
String formatFigure(String value, Unit unit, int? decimals) =>
    '${formatNumber(roundNumber(value, decimals))}\u00A0${unit.label}';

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

/// `30 770 Md`, `1,46 Md`, `285,7 M`: three digits or more, to compare large figures. Small ones
/// have at most [decimals].
String formatLarge(num number, {int? decimals}) {
  for (final (unit, symbol) in [(1e9, 'Md'), (1e6, 'M')]) {
    final scaled = number / unit;
    if (scaled.abs() < 1) continue;
    final kept = scaled.abs() >= 100
        ? 0
        : scaled.abs() >= 10
        ? 1
        : 2;
    return '${formatNumber(scaled.toStringAsFixed(kept))}\u00A0$symbol';
  }
  return formatNumber(roundNumber(_plain(number), decimals));
}

/// `1er`, `2e`.
String formatRank(int rank) => rank == 1 ? '1er' : '${rank}e';

/// Between 0 and 1. Null if one of them is not known, or if [whole] is 0.
double? shareOf(int? part, int? whole) =>
    part == null || whole == null || whole == 0 ? null : part / whole;

/// `54,67 %`: two decimals, as the results of elections are published.
String formatVoteShare(double share) =>
    '${formatNumber((share * 100).toStringAsFixed(2))}\u00A0%';

/// `Présidentielle 2022, 1er tour`.
String electionTitle(String name, int? round) =>
    round == null ? name : '$name, ${formatRank(round)} tour';

/// `5e sur 196`, `1er ex æquo sur 213`.
String formatStanding(Rank rank) =>
    '${formatRank(rank.rank)}${rank.isTied ? ' ex æquo' : ''} sur ${rank.among}';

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

/// `en 1918`, `de 1918 à 1920`, or the days when they are known.
String formatEventPeriod(Period period) {
  final Period(:from, :to) = period;
  if (from.precision == 'day' && to.precision == 'day') {
    return formatPeriod(period);
  }
  final first = from.earliest?.year;
  // The end is not included.
  final last = to.latest?.subtract(const Duration(days: 1)).year;
  return switch ((first, last)) {
    (final first?, final last?) when first == last => 'en $first',
    (final first?, final last?) => 'de $first à $last',
    (final first?, null) when to.precision == 'open' => 'depuis $first',
    (final first?, null) => 'à partir de $first',
    (null, final last?) => 'jusqu’en $last',
    (null, null) => 'dates inconnues',
  };
}

/// `35 000 morts`, `moins de 10 000 morts`. What is not known is never written as zero.
String formatDeaths(WorldEvent event) => switch (event) {
  WorldEvent(:final deaths?) => formatCount(deaths, 'mort', 'morts'),
  WorldEvent(:final deathsBelow?) =>
    'moins de ${formatCount(deathsBelow, 'mort', 'morts')}',
  _ => 'nombre de morts inconnu',
};

/// `12 batailles connues, dont 2 ce jour-là`, or `environ 3 400 morts en un an`.
String formatFights(ConflictZone zone) {
  if (zone.fights == 0) {
    return switch (zone.deaths) {
      final deaths? =>
        'environ ${formatCount(_rounded(deaths), 'mort', 'morts')} en un an',
      null => 'nombre de morts inconnu',
    };
  }
  final all = formatCount(zone.fights, 'bataille connue', 'batailles connues');
  return zone.ongoingFights == 0
      ? all
      : '$all, dont ${zone.ongoingFights} ce jour-là';
}

/// An estimate, down to its two leading digits: 46 348 reads as 46 000.
int _rounded(int count) {
  var step = 1;
  while (count ~/ step >= 100) {
    step *= 10;
  }
  return (count / step).round() * step;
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
  'forecast' => 'Projection',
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

String licenseLabel(String license) =>
    license.isEmpty ? 'Licence non renseignée' : 'Licence : $license';

String authorityLabel(String? authority) => switch (authority) {
  'official' => 'Source officielle',
  'international' => 'Organisme international',
  'community' => 'Recherche ou projet collaboratif',
  null => 'Source non classée',
  _ => authority,
};

/// The name of a company, with its code when it is known.
String contractorLabel(Contractor contractor) => contractor.code.isEmpty
    ? contractor.name
    : '${contractor.name} (${contractor.scheme.toUpperCase()} ${contractor.code})';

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
  'district' => 'Arrondissement',
  'county' => 'Comté',
  'region' => 'Région',
  'state' => 'État',
  'country' => 'Pays',
  _ => level,
};

String formatCompany(CompanyPoint company) =>
    company.name.isEmpty ? 'Société sans nom connu' : company.name;

String formatInfrastructure(InfrastructurePoint point) => point.name.isEmpty
    ? point.code.isEmpty
          ? 'Sans nom connu'
          : point.code
    : point.name;

/// `900 MW`. The zeros that end the decimals say nothing.
String formatSize(String size, String unit) => [
  formatNumber(
    size.contains('.') ? size.replaceFirst(RegExp(r'\.?0+$'), '') : size,
  ),
  if (unit.isNotEmpty) unit,
].join('\u00A0');

/// `depuis le 1er mars 1962`, `de 1950 à 1985`, or what is known of it.
String formatSpan(Bound from, Bound to) {
  final (start, end) = (_date(from), _end(to));
  if (from.precision == 'day' && to.precision == 'day') {
    final first = from.earliest!;
    if (first == DateTime.utc(first.year) &&
        to.earliest == DateTime.utc(first.year + 1)) {
      return 'en ${first.year}';
    }
  }
  return switch ((start, end)) {
    (final start?, final end?) => 'début : $start, fin : $end',
    (final start?, null) when to.precision == 'open' => 'depuis : $start',
    (final start?, null) => 'début : $start, fin inconnue',
    (null, final end?) => 'jusqu’à : $end',
    (null, null) when to.precision == 'open' => 'depuis une date inconnue',
    (null, null) => 'dates inconnues',
  };
}

/// Some sources write a name as in the middle of a sentence.
String sentence(String text) =>
    text.isEmpty ? text : '${text[0].toUpperCase()}${text.substring(1)}';

/// The dates of studies, or null. Sources rarely say when they ended: a missing end means nothing.
String? formatStudyDates(Bound from, Bound to) {
  final (start, end) = (_date(from), _end(to));
  if (start == null && end == null) return null;
  return [
    if (start != null) 'début : $start',
    if (end != null) 'fin : $end',
  ].join(', ');
}

/// The end is not included: the last day is the one before.
String? _end(Bound to) => to.precision == 'day'
    ? formatDay(to.earliest!.subtract(const Duration(days: 1)))
    : _date(to);

/// Of something that lasts a moment. Null if there is no date.
String? formatMoment(Bound bound) => _date(bound);

/// A day, a month, a year or a decade. Null if there is no date.
String? _date(Bound bound) {
  final Bound(:earliest, :latest, :precision) = bound;
  if (earliest == null || latest == null) return null;
  return switch (precision) {
    'day' => formatDay(earliest),
    'month' => DateFormat('MMMM y', 'fr').format(earliest),
    'year' => '${earliest.year}',
    'decade' => 'années ${earliest.year}',
    _ => 'entre le ${formatDay(earliest)} et le ${formatDay(latest)}',
  };
}

/// The value of a fact, with what it means.
String formatCompanyFact(CompanyFact fact) => switch (fact.kind) {
  'life' => switch (fact.to.precision) {
    'open' =>
      'Création : ${_date(fact.from) ?? 'date inconnue'}, toujours en activité',
    _ =>
      'Création : ${_date(fact.from) ?? 'date inconnue'}, '
          'fin : ${_date(fact.to) ?? 'date inconnue'}',
  },
  'code' => '${fact.label} : ${fact.value}',
  'headquarters' => [
    fact.value.isEmpty ? 'Ville inconnue' : fact.value,
    if (fact.country.isNotEmpty) '(${fact.country})',
  ].join(' '),
  'workforce' => '${_grouped(fact.value)} salariés',
  _ when fact.label.isNotEmpty => fact.label,
  _ => fact.value,
};

/// Groups the digits of each number of a text such as `1000 à 1999`.
String _grouped(String text) =>
    text.replaceAllMapped(RegExp(r'\d+'), (number) => formatNumber(number[0]!));

/// In the order of the page of a company.
const companyFactKinds = [
  'life',
  'headquarters',
  'activity',
  'workforce',
  'name',
  'legal-form',
  'code',
];

String companyFactLabel(String kind) => switch (kind) {
  'life' => 'Existence',
  'headquarters' => 'Siège',
  'activity' => 'Activité',
  'workforce' => 'Effectif',
  'name' => 'Noms',
  'legal-form' => 'Forme juridique',
  'code' => 'Identifiants',
  _ => kind,
};

/// `620 Md $ US`, `1,2 M de personnes`.
String formatLinkValue(int value, String unit) => switch (unit) {
  'USD' => '${formatLarge(value)}\u00A0\$\u00A0US',
  'person' =>
    value.abs() >= 1000000
        ? '${formatLarge(value)} de personnes'
        : formatCount(value, 'personne', 'personnes'),
  final other => '${formatLarge(value)}\u00A0$other',
};

/// `12 %`, `moins de 1 %`.
String formatShare(double share) => share < 0.01
    ? 'moins de 1\u00A0%'
    : '${(share * 100).round()}\u00A0% du total';

/// `depuis le 4 avril 1949`, or what is known of it.
String formatMembership(Period period) =>
    // Without a date, the bounds only say when it was possible.
    period.from.precision == 'approximate'
    ? 'date de début non indiquée par la source'
    : formatTerm(period);
