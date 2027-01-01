import 'package:intl/intl.dart';

import 'api.dart';
import 'networks/infrastructures_api.dart';
import 'languages.dart';

/// `1 January 1980`.
String formatDay(DateTime day) {
  final number = day.day == 1 && language == Language.french
      ? '1er'
      : '${day.day}';
  return '$number ${_month(day)}';
}

/// `January 1980`.
String _month(DateTime day) => DateFormat('MMMM y', language.code).format(day);

/// Writes [count] in a text that depends on it, such as `1 death` or `2,000 deaths`.
String counted(int count, String Function(int count, String number) text) =>
    text(count, formatNumber('$count'));

/// Groups the digits of a number without converting it, so it stays exact.
String formatNumber(String number) {
  final match = RegExp(r'^(-?)(\d+)(?:\.(\d+))?$').firstMatch(number);
  if (match == null) return number;
  final whole = match[2]!.replaceAllMapped(
    RegExp(r'\d(?=(\d{3})+$)'),
    (digit) => '${digit[0]}${texts.numberGroup}',
  );
  return [
    if (match[1]!.isNotEmpty) '\u2212',
    whole,
    if (match[3] case final decimals?) '${texts.numberDecimal}$decimals',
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

/// `67.6M`, for a place where the exact number does not fit. Small ones stay exact.
String formatShort(num number) => number.abs() < 10000
    ? formatNumber(_plain(number))
    : NumberFormat.compact(locale: language.code).format(number);

/// `30,770 bn`, `1.46 bn`, `286 M`: three digits or more, to compare large figures. Small ones
/// have at most [decimals].
String formatLarge(num number, {int? decimals}) {
  for (final (unit, symbol) in [
    (1e9, texts.numberBillion),
    (1e6, texts.numberMillion),
  ]) {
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

/// `1st`, `2nd`, `11th`.
String formatRank(int rank) => switch (language) {
  Language.french => rank == 1 ? '1er' : '${rank}e',
  Language.english => switch ((rank % 10, rank % 100)) {
    (1, != 11) => '${rank}st',
    (2, != 12) => '${rank}nd',
    (3, != 13) => '${rank}rd',
    _ => '${rank}th',
  },
};

/// A date that the API gives in French words, such as `années 1850`, in the language of the
/// application. As it is if it is written in another way.
String formatWrittenDate(String text) {
  final found = RegExp(
    r'^(années |vers )?([IVX]+|[\d ]*\d)(?:er|e)?( siècle| millénaire)?( av\. J\.-C\.)?$',
  ).firstMatch(text);
  if (language == Language.french || found == null) return text;
  final number = found[2]!.replaceAll(' ', '');
  final written = switch ((found[1], found[3])) {
    ('années ', _) => 'the ${number}s',
    ('vers ', _) => 'around ${formatNumber(number)}',
    (_, ' siècle') => '${formatRank(_fromRoman(number))} century',
    (_, ' millénaire') => '${formatRank(_fromRoman(number))} millennium',
    _ => number,
  };
  return found[4] == null ? written : '$written BC';
}

int _fromRoman(String text) {
  const values = {'I': 1, 'V': 5, 'X': 10};
  final digits = [for (final letter in text.split('')) values[letter] ?? 0];
  var sum = 0;
  for (final (index, digit) in digits.indexed) {
    sum += digit < (digits.elementAtOrNull(index + 1) ?? 0) ? -digit : digit;
  }
  return sum;
}

/// Between 0 and 1. Null if one of them is not known, or if [whole] is 0.
double? shareOf(int? part, int? whole) =>
    part == null || whole == null || whole == 0 ? null : part / whole;

/// `54.67%`: two decimals, as the results of elections are published.
String formatVoteShare(double share) =>
    texts.percent(formatNumber((share * 100).toStringAsFixed(2)));

/// `Présidentielle 2022, 1st round`.
String electionTitle(String name, int? round) =>
    round == null ? name : texts.electionRound(name, formatRank(round));

/// `5th of 196`, `joint 1st of 213`.
String formatStanding(Rank rank) => (rank.isTied
    ? texts.standingTied
    : texts.standing)(formatRank(rank.rank), rank.among);

String _plain(num number) => '$number'.replaceFirst(RegExp(r'\.0$'), '');

/// `1 January 1980`, `year 1980`, or both ends when they are not that simple.
String formatPeriod(Period period) {
  final Period(:from, :to) = period;
  if (from.precision == 'day' && to.precision == 'day') {
    final start = from.earliest!;
    final end = to.earliest!.subtract(const Duration(days: 1));
    if (end == start) return formatDay(start);
    if (start == DateTime.utc(start.year) &&
        to.earliest == DateTime.utc(start.year + 1)) {
      return texts.yearOf(start.year);
    }
    return texts.daysBetween(formatDay(start), formatDay(end));
  }
  return texts.bounds(_bound(from), _bound(to));
}

/// `in 1918`, `from 1918 to 1920`, or the days when they are known.
String formatEventPeriod(Period period) {
  final Period(:from, :to) = period;
  if (from.precision == 'day' && to.precision == 'day') {
    return formatPeriod(period);
  }
  final first = from.earliest?.year;
  // The end is not included.
  final last = to.latest?.subtract(const Duration(days: 1)).year;
  return switch ((first, last)) {
    (final first?, final last?) when first == last => texts.inYear(first),
    (final first?, final last?) => texts.yearsBetween(first, last),
    (final first?, null) when to.precision == 'open' => texts.sinceYear(first),
    (final first?, null) => texts.fromYear(first),
    (null, final last?) => texts.untilYear(last),
    (null, null) => texts.datesUnknown,
  };
}

/// `35,000 deaths`, `fewer than 10,000 deaths`. What is not known is never written as zero.
String formatDeaths(WorldEvent event) => switch (event) {
  WorldEvent(:final deaths?) => counted(deaths, texts.deaths),
  WorldEvent(:final deathsBelow?) => texts.deathsBelow(
    counted(deathsBelow, texts.deaths),
  ),
  _ => texts.deathsUnknown,
};

/// `12 known battles, 2 of them that day`, or `about 3,400 deaths in one year`.
String formatFights(ConflictZone zone) {
  if (zone.fights == 0) {
    return switch (zone.deaths) {
      final deaths? => texts.deathsInYear(
        counted(_rounded(deaths), texts.deaths),
      ),
      null => texts.deathsUnknown,
    };
  }
  final all = counted(zone.fights, texts.battles);
  return zone.ongoingFights == 0
      ? all
      : texts.battlesThatDay(all, zone.ongoingFights);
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
  if (bound.precision == 'open') return texts.boundNone;
  final Bound(:earliest, :latest) = bound;
  if (earliest == null || latest == null) return texts.boundUnknown;
  return earliest == latest
      ? formatDay(earliest)
      : texts.boundBetween(formatDay(earliest), formatDay(latest));
}

/// `since 14 May 2017`, `from 8 January 1959 to 14 April 1962`, `from 2014 to 2020`.
String formatTerm(Period period) {
  final Period(:from, :to) = period;
  final still = to.precision == 'open';
  final start = switch (from) {
    Bound(precision: 'day', :final earliest?) =>
      (still ? texts.termSinceDay : texts.termFromDay)(formatDay(earliest)),
    Bound(precision: 'open' || 'unknown') => texts.termFromUnknown,
    _ => (still ? texts.termSince : texts.termFrom)(_roughly(from)),
  };
  final end = switch (to) {
    Bound(precision: 'open') => null,
    Bound(precision: 'unknown') => texts.termToUnknown,
    Bound(precision: 'day', :final earliest?) => texts.termToDay(
      formatDay(earliest),
    ),
    // Only the latest possible day means something to a reader.
    Bound(precision: 'approximate', :final latest?) => texts.termToLatest(
      formatDay(latest),
    ),
    _ => texts.termTo(_roughly(to)),
  };
  return [start, ?end].join(' ');
}

/// `May 2014`, `2014`, or both ends of a wider period.
String _roughly(Bound bound) => switch (bound) {
  Bound(precision: 'month', :final earliest?) => _month(earliest),
  Bound(precision: 'year', :final earliest?) => '${earliest.year}',
  Bound(:final earliest?, :final latest?) =>
    '${earliest.year}\u2013${latest.year}',
  _ => texts.someDate,
};

String formatNames(Names names) => names.known.isEmpty
    ? texts.territoryUnnamed
    : names.known.join(texts.namesOr);

/// `Name in German`, or null for a name in the language of the application.
String? nameLanguageNote(Names names) => switch (names.language) {
  null => null,
  'en' => texts.nameInEnglish,
  'fr' => texts.nameInFrench,
  'de' => texts.nameInGerman,
  'es' => texts.nameInSpanish,
  'it' => texts.nameInItalian,
  final code => texts.nameInOther(code),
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

/// The words of the API, in the language of the application. A new one is shown as it is.
String coverageLabel(String status) => switch (status) {
  'available' => texts.coverageAvailable,
  'partial' => texts.coveragePartial,
  'stale' => texts.coverageStale,
  'collecting' => texts.coverageCollecting,
  'identified' => texts.coverageIdentified,
  'unavailable' => texts.coverageUnavailable,
  _ => status,
};

String figureStatusLabel(String status) => switch (status) {
  'reported' => texts.figureReported,
  'provisional' => texts.figureProvisional,
  'estimated' => texts.figureEstimated,
  'forecast' => texts.figureForecast,
  'missing' => texts.figureMissing,
  'not_applicable' => texts.figureNotApplicable,
  'not_collected' => texts.figureNotCollected,
  'suppressed' => texts.figureSuppressed,
  _ => status,
};

String roleLabel(String role) => switch (role) {
  'reference' => texts.roleReference,
  'enrichment' => texts.roleEnrichment,
  'validation' => texts.roleValidation,
  _ => role,
};

String licenseLabel(String license) =>
    license.isEmpty ? texts.licenseUnknown : texts.license(license);

String authorityLabel(String? authority) => switch (authority) {
  'official' => texts.authorityOfficial,
  'international' => texts.authorityInternational,
  'community' => texts.authorityCommunity,
  null => texts.authorityUnknown,
  _ => authority,
};

/// The name of a company, with its code when it is known.
String contractorLabel(Contractor contractor) => contractor.code.isEmpty
    ? contractor.name
    : '${contractor.name} (${contractor.scheme.toUpperCase()} ${contractor.code})';

/// `271,336.50 € excl. tax`. The cents are left out when there are none.
String formatAmount(Amount amount) {
  final number = formatNumber(amount.value.replaceFirst(RegExp(r'\.0+$'), ''));
  final currency = switch (amount.currency) {
    'EUR' => '€',
    'USD' => texts.dollars,
    final code => code,
  };
  final tax = switch (amount.withTax) {
    true => ' ${texts.afterTax}',
    false => ' ${texts.beforeTax}',
    null => '',
  };
  return '$number\u00A0$currency$tax';
}

String formatPlace(WorkPlace place) => place.name.isEmpty
    ? '${placeLevelLabel(place.level)} ${place.code}'
    : place.name;

String placeLevelLabel(String level) => switch (level) {
  'address' => texts.levelAddress,
  'municipality' => texts.levelMunicipality,
  'department' => texts.levelDepartment,
  'district' => texts.levelDistrict,
  'county' => texts.levelCounty,
  'region' => texts.levelRegion,
  'state' => texts.levelState,
  'country' => texts.levelCountry,
  _ => level,
};

String formatCompany(CompanyPoint company) =>
    company.name.isEmpty ? texts.companyUnnamed : company.name;

String formatInfrastructure(InfrastructurePoint point) => point.name.isEmpty
    ? point.code.isEmpty
          ? texts.unnamed
          : point.code
    : point.name;

/// `900 MW`. The zeros that end the decimals say nothing.
String formatSize(String size, String unit) => [
  formatNumber(
    size.contains('.') ? size.replaceFirst(RegExp(r'\.?0+$'), '') : size,
  ),
  if (unit.isNotEmpty) unit,
].join('\u00A0');

/// `since: 1 March 1962`, `start: 1950, end: 1985`, or what is known of it.
String formatSpan(Bound from, Bound to) {
  final (start, end) = (_date(from), _end(to));
  if (from.precision == 'day' && to.precision == 'day') {
    final first = from.earliest!;
    if (first == DateTime.utc(first.year) &&
        to.earliest == DateTime.utc(first.year + 1)) {
      return texts.inYear(first.year);
    }
  }
  return switch ((start, end)) {
    (final start?, final end?) => texts.bounds(start, end),
    (final start?, null) when to.precision == 'open' => texts.spanSince(start),
    (final start?, null) => texts.spanFrom(start),
    (null, final end?) => texts.spanUntil(end),
    (null, null) when to.precision == 'open' => texts.spanSinceUnknown,
    (null, null) => texts.datesUnknown,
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
    if (start != null) texts.startOn(start),
    if (end != null) texts.endOn(end),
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
    'month' => _month(earliest),
    'year' => '${earliest.year}',
    'decade' => texts.decade(earliest.year),
    _ => texts.boundBetween(formatDay(earliest), formatDay(latest)),
  };
}

/// The value of a fact, with what it means.
String formatCompanyFact(CompanyFact fact) => switch (fact.kind) {
  'life' => switch (fact.to.precision) {
    'open' => texts.companyActive(_date(fact.from) ?? texts.dateUnknown),
    _ => texts.companyEnded(
      _date(fact.from) ?? texts.dateUnknown,
      _date(fact.to) ?? texts.dateUnknown,
    ),
  },
  'code' => texts.labelled(fact.label, fact.value),
  'headquarters' => [
    fact.value.isEmpty ? texts.cityUnknown : fact.value,
    if (fact.country.isNotEmpty) '(${fact.country})',
  ].join(' '),
  'workforce' => texts.employees(_grouped(fact.value)),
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
  'life' => texts.factLife,
  'headquarters' => texts.factHeadquarters,
  'activity' => texts.factActivity,
  'workforce' => texts.factWorkforce,
  'name' => texts.factNames,
  'legal-form' => texts.factLegalForm,
  'code' => texts.factCodes,
  _ => kind,
};

/// `620 bn US$`, `1.2 M people`.
String formatLinkValue(int value, String unit) => switch (unit) {
  'USD' => '${formatLarge(value)}\u00A0${texts.dollars}',
  'person' =>
    value.abs() >= 1000000
        ? texts.peopleMillions(formatLarge(value))
        : counted(value, texts.people),
  final other => '${formatLarge(value)}\u00A0$other',
};

/// `12% of the total`, `less than 1%`.
String formatShare(double share) => share < 0.01
    ? texts.shareTiny
    : texts.shareOfTotal(texts.percent('${(share * 100).round()}'));

/// `since 4 April 1949`, or what is known of it.
String formatMembership(Period period) =>
    // Without a date, the bounds only say when it was possible.
    period.from.precision == 'approximate'
    ? texts.startNotGiven
    : formatTerm(period);
