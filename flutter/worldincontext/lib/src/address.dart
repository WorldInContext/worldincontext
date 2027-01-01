import 'package:flutter/foundation.dart';

import 'api.dart';
import 'json.dart';

/// What takes the whole screen. The names are those of the addresses.
enum WorldPage { map, race, progress, hemicycle, network, front }

/// A territory whose divisions are on the map, and the key of the perspective that draws them.
typedef EnteredAddress = ({String id, String perspective});

/// What the application shows, as an address that opens it again:
/// `/map?day=1914-08-01&color=indicator:population&place=…`.
///
/// It only has codes of the API and words that are never translated: an address must keep its
/// meaning in another language, and in later versions. What an address does not say is left as it
/// is, or as it is at the start; what it has and nobody knows is ignored.
@immutable
class WorldAddress {
  const WorldAddress({
    this.page = WorldPage.map,
    this.day,
    this.borders,
    this.entered = const [],
    this.color,
    this.election,
    this.layers = const [],
    this.line,
    this.subject,
    this.filter,
    this.around,
    this.mark,
    this.place,
    this.indicator,
    this.year,
    this.country,
    this.chamber,
    this.ballot,
    this.byGroup = false,
    this.kind,
    this.node,
    this.window,
  });

  /// Reads the part of the address after `#`. Anything else, such as a link received by e-mail, is
  /// the start of the application.
  factory WorldAddress.parse(Uri uri) {
    final page = uri.path.startsWith('/')
        ? WorldPage.values.asNameMap()[uri.path.substring(1)]
        : null;
    final Map<String, String> query;
    try {
      query = uri.queryParameters;
    } on Object {
      return const WorldAddress(); // cut in the middle of a character
    }
    if (page == null) return const WorldAddress();
    String? read(String name) => switch (query[name]) {
      null || '' => null,
      final value => value,
    };
    List<String> list(String name) => [
      for (final one in (read(name) ?? '').split(','))
        if (one.isNotEmpty) one,
    ];
    return WorldAddress(
      page: page,
      day: _day(read('day')),
      borders: read('borders'),
      entered: [
        for (final one in list('within'))
          if (one.indexOf(':') case final cut when cut > 0)
            (id: one.substring(0, cut), perspective: one.substring(cut + 1)),
      ],
      color: read('color'),
      election: read('election'),
      layers: list('layers'),
      line: read('line'),
      subject: read('subject'),
      filter: read('filter'),
      around: read('around'),
      mark: read('mark'),
      place: read('place'),
      indicator: read('indicator'),
      year: int.tryParse(read('year') ?? ''),
      country: read('country'),
      chamber: read('chamber'),
      ballot: read('ballot'),
      byGroup: read('seats') == 'groups',
      kind: read('kind'),
      node: read('node'),
      window: read('window'),
    );
  }

  /// The value of [color] when the territories have none.
  static const noColor = 'none';

  /// The value of [kind] for all of them.
  static const allKinds = 'all';

  final WorldPage page;
  final DateTime? day;

  /// The key of the perspective.
  final String? borders;

  /// From the whole map to the one that is shown.
  final List<EnteredAddress> entered;

  /// The code of the topic that colours the territories, or [noColor].
  final String? color;
  final String? election;

  /// The codes of the topics above the colour.
  final List<String> layers;

  /// The line whose subjects are listed.
  final String? line;

  /// The code of the topic that the panel is about, then what is chosen in it: a search or a
  /// category, a territory, and what is open.
  final String? subject, filter, around, mark;

  /// The territory whose profile is open.
  final String? place;

  /// Of the race: its indicator, its year, and the country that is followed.
  final String? indicator;
  final int? year;

  /// The country that the race follows, or that the progress details.
  final String? country;

  /// Of the hemicycle, or of the network.
  final String? chamber;
  final String? ballot;
  final bool byGroup;

  /// Of the network: a kind of interest or [allKinds], and who is in the middle.
  final String? kind, node;

  /// The window above the page: see [WindowAddress].
  final String? window;

  /// What an address says, in its order.
  Map<String, String> get _query => {
    'day': ?(day == null ? null : isoDay(day!)),
    'borders': ?borders,
    if (entered.isNotEmpty)
      'within': [for (final one in entered) '${one.id}:${one.perspective}']
          .join(','),
    'color': ?color,
    'election': ?election,
    if (layers.isNotEmpty) 'layers': layers.join(','),
    'line': ?line,
    'subject': ?subject,
    'filter': ?filter,
    'around': ?around,
    'mark': ?mark,
    'place': ?place,
    'indicator': ?indicator,
    'year': ?year?.toString(),
    'country': ?country,
    'chamber': ?chamber,
    'ballot': ?ballot,
    if (byGroup) 'seats': 'groups',
    'kind': ?kind,
    'node': ?node,
    'window': ?window,
  };

  /// Without `:`, `,` nor `/` encoded: they mean nothing there, and a person may read it.
  Uri get uri {
    final query = [
      for (final MapEntry(:key, :value) in _query.entries)
        '$key=${Uri.encodeQueryComponent(value)}',
    ].join('&');
    if (query.isEmpty && page == WorldPage.map) return Uri(path: '/');
    return Uri.parse(
      '/${page.name}${query.isEmpty ? '' : '?'}'
      '${query.replaceAll('%3A', ':').replaceAll('%2C', ',').replaceAll('%2F', '/')}',
    );
  }

  WorldAddress withWindow(String? window) => WorldAddress(
    page: page,
    day: day,
    borders: borders,
    entered: entered,
    color: color,
    election: election,
    layers: layers,
    line: line,
    subject: subject,
    filter: filter,
    around: around,
    mark: mark,
    place: place,
    indicator: indicator,
    year: year,
    country: country,
    chamber: chamber,
    ballot: ballot,
    byGroup: byGroup,
    kind: kind,
    node: node,
    window: window,
  );

  /// Whether the button of the browser that goes back must come back to [before]. Otherwise this
  /// address takes its place: years that follow each other, a text that is typed, and what only
  /// completes it.
  bool isStepFrom(WorldAddress before) {
    if (page != before.page) return true;
    final (old, now) = (before._query, _query);
    return {...old.keys, ...now.keys}.any(
      (name) =>
          old[name] != now[name] &&
          !(name == 'window' &&
              WindowAddress.isSearch(old[name]) &&
              WindowAddress.isSearch(now[name])) &&
          !_moving.contains(name) &&
          !(_completed.contains(name) &&
              (old[name] == null || now[name] == null)),
    );
  }

  static const _moving = {'day', 'year'};

  /// Chosen by the application once the answers of the API are there.
  static const _completed = {'borders', 'chamber', 'ballot', 'indicator'};

  @override
  bool operator ==(Object other) =>
      other is WorldAddress &&
      other.page == page &&
      mapEquals(other._query, _query);

  @override
  int get hashCode => uri.toString().hashCode;

  @override
  String toString() => '$uri';
}

/// The windows that have an address, as [WorldAddress.window] and as the name of their route.
abstract final class WindowAddress {
  static String ballot(String id) => 'ballot:$id';
  static String person(String scheme, String code) => 'person:$scheme/$code';
  static String text(String chamber, String code) => 'text:$chamber/$code';

  /// A discovery or a work.
  static String creation(String code) => 'creation:$code';

  /// A company or an institution.
  static String organization(OrganizationKind kind, String id) =>
      '${_organizations[kind]}:$id';

  static const _organizations = {
    OrganizationKind.companies: 'company',
    OrganizationKind.institutions: 'institution',
  };

  static ({OrganizationKind kind, String id})? readOrganization(String window) {
    for (final MapEntry(key: kind, value: name) in _organizations.entries) {
      final id = window.startsWith('$name:')
          ? window.substring(name.length + 1)
          : '';
      if (id.isNotEmpty) return (kind: kind, id: id);
    }
    return null;
  }

  /// The name of the route of the general search. What is typed is only in its address.
  static const searchRoute = 'search';

  static String search(String text) => '$searchRoute:$text';

  static bool isSearch(String? window) =>
      window != null && window.startsWith('$searchRoute:');

  /// What is looked for. Null if [window] is not the search.
  static String? readSearch(String window) =>
      isSearch(window) ? window.substring(searchRoute.length + 1) : null;
}

/// Null for anything that is not a day, such as February 31st.
DateTime? _day(String? text) {
  if (text == null || !RegExp(r'^\d{4}-\d\d-\d\d$').hasMatch(text)) return null;
  final day = DateTime.tryParse('${text}T00:00:00Z');
  return day != null && day.year > 0 && isoDay(day) == text ? day : null;
}
