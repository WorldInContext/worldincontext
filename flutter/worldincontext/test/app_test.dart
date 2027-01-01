import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:worldincontext/src/api.dart';
import 'package:worldincontext/src/app.dart';
import 'package:worldincontext/src/breakdown_section.dart';
import 'package:worldincontext/src/config.dart';
import 'package:worldincontext/src/format.dart';
import 'package:worldincontext/src/culture/front_controller.dart';
import 'package:worldincontext/src/culture/front_view.dart';
import 'package:worldincontext/src/icons.dart';
import 'package:worldincontext/src/layers.dart';
import 'package:worldincontext/src/languages.dart';
import 'package:worldincontext/src/lines.dart';
import 'package:worldincontext/src/freshness.dart';
import 'package:worldincontext/src/lines_view.dart';
import 'package:worldincontext/src/parts.dart';
import 'package:worldincontext/src/politics/politics_api.dart';
import 'package:worldincontext/src/race_controller.dart';
import 'package:worldincontext/src/search_window.dart';
import 'package:worldincontext/src/world_controller.dart';

typedef Json = Map<String, Object?>;

Json fixture(String name) =>
    jsonDecode(File('test/fixtures/$name.json').readAsStringSync()) as Json;

/// The figures of the only indicator of a profile.
Json population(Json profile) =>
    (profile['indicators']! as List<Object?>).single! as Json;

/// The answers when an administrator has added life expectancy, that Germany does not have.
void addLifeExpectancy(FakeClient client) {
  final indicators = fixture('indicators');
  (indicators['indicators']! as List<Object?>).add({
    'code': 'life',
    'name': 'Espérance de vie',
    'definition': 'À la naissance.',
    'theme': 'Santé',
    'unit': {'code': 'year', 'name': 'années', 'symbol': 'ans'},
    'decimals': 1,
    'scale': {
      'limits': ['60', '70.5'],
      'high': '#2E9E5B',
      'low': null,
    },
    'is_yearly': true,
    'dimensions': [
      {
        'code': 'sex',
        'name': 'Sexe',
        'values': [
          {'code': 'F', 'name': 'Femmes'},
          {'code': 'M', 'name': 'Hommes'},
        ],
      },
    ],
  });
  client.overrides['indicators'] = indicators;

  final profile = fixture('france-2020');
  final figure = {
    ...(population(profile)['figures']! as List<Object?>).last! as Json,
    'value': '82.26',
    'unit': {'code': 'year', 'name': 'années', 'symbol': 'ans'},
    'role': 'reference',
  };
  (profile['indicators']! as List<Object?>).add({
    'indicator': 'life',
    'last_day': null,
    'figures': [figure],
  });
  client.overrides['france-2020'] = profile;

  final map = fixture('map-2020');
  (map['context']! as Json)['indicator'] = 'life';
  final france = (map['features']! as List<Object?>).first! as Json;
  ((france['properties']! as Json)['figure']! as Json)['value'] = '82.26';
  client.overrides['map-2020 life'] = map;
}

/// Twelve countries from 2018 to 2020. France is 12th, then 1st, then without a figure.
Json longRace() => {
  ...fixture('race'),
  'from': 2018,
  'to': 2020,
  'countries': [
    for (var index = 0; index < 11; index++)
      {
        'territory_id': 'country-$index',
        'names': ['Pays ${index + 1}'],
        'other_names': <Object?>[],
        'values': [
          for (var year = 0; year < 3; year++) '${1200 - index * 100}000000',
        ],
        'projected': [2020],
      },
    {
      'territory_id': '851a7847-a947-4788-828a-e200b9cc543e',
      'names': ['France'],
      'other_names': <Object?>[],
      'values': ['5000000', '1500000000', null],
      'projected': <Object?>[],
    },
  ],
};

/// The names of the database in English, from the file that fills it.
final Json translations = {
  'rows': [
    for (final MapEntry(:key, :value) in (jsonDecode(
      File(
        '../../python/backoffice/src/worldincontext/wording/'
        'translations/en.json',
      ).readAsStringSync(),
    ) as Json).entries)
      {'text': key, 'translation': value},
  ],
};

/// Answers with the fixtures. [hold] keeps the answers for a day until it completes.
class FakeClient implements ApiClient {
  final requests = <String>[];
  final hold = <String, Completer<void>>{};
  final overrides = <String, Json>{};
  ApiException? failure;
  bool politics = false;

  /// The kinds of answers that are not found.
  final missing = <String>{};

  /// The territories without a profile.
  final closed = <String>{};

  /// The last language asked for each kind of answers.
  final languages = <String, String>{};

  /// This API has no users.
  @override
  ApiSession? get session => null;

  @override
  void close() {}

  @override
  Future<T> get<T>(
    List<String> path, {
    Map<String, String> query = const {},
    required T Function(Json json) decode,
    Cancellation? cancellation,
    String? token,
  }) async {
    final day = query['at'] ?? '';
    final kind = switch (path.last) {
      _ when path[1] == 'links' => 'links ${path[2]}',
      'government' => 'government',
      _ when path[1] == 'heritage' => path.length == 3 ? 'site' : 'heritage',
      _ when path[1] == 'biographies' =>
        path.length == 3 ? 'biography' : 'biographies',
      'events' when path.contains('territories') => 'history',
      'progress' when path.contains('territories') => 'territory-progress',
      'elections' when path.contains('territories') => 'territory-elections',
      'map' when path.contains('elections') => 'election-map',
      _ when path[1] == 'elections' && path.length > 2 => 'election-result',
      _ when path.contains('places') => 'works-town',
      _ when path.contains('texts') => 'text',
      _ when path[1] == 'people' && path.length == 4 => 'person',
      _ when path[1] == 'creations' && path.length == 3 => 'creation',
      _
          when path.length == 3 &&
              (path[1] == 'companies' || path[1] == 'institutions') =>
        'company',
      'figures' => 'infrastructure-figures',
      _ when path.length > 3 => path.last,
      _ => path[1],
    };
    requests.add(
      [
        kind,
        day,
        ?query['text'],
        if (query['nature'] case final nature? when nature != 'works') nature,
        ?query['search'],
        ?query['kind'],
        ?query['indicator'],
        ?query['domain'],
        ?query['place'],
        ?query['period'],
        ?query['territory_id'],
        ?query['within'],
      ].join(' ').trim(),
    );
    if (query['language'] case final language?) languages[kind] = language;
    await hold[day]?.future;
    if (failure case final failure?) throw failure;
    if (missing.contains(kind)) {
      throw ApiErrorResponse(
        status: 404,
        code: kind == 'person' ? 'person_not_found' : 'result_not_found',
        message: '',
      );
    }
    final year = day.split('-').first;
    final name = switch (kind) {
      'queries' => path.last,
      'indicators' => 'indicators',
      'timeline' => 'timeline',
      'map' => year == '2020' ? 'map-2020' : 'map-1980',
      'territories' => 'france-$year',
      'government' => 'government-$year',
      'works' || 'works-town' => '$kind-2020',
      'companies' => 'companies-1980',
      'infrastructures' =>
        query['kind'] == 'roads'
            ? 'infrastructures-lines'
            : 'infrastructures-points',
      'links organization' => 'members',
      'links territory' => year == '1980' ? 'links' : 'no-links',
      _ => kind,
    };
    if ((kind == 'parliament' || kind == 'laws') && !politics) {
      throw const ApiErrorResponse(
        status: 404,
        code: 'profile_unavailable',
        message: '',
      );
    }
    if (name == 'no-links' && !overrides.containsKey(name)) {
      return decode({'at': day, 'groups': <Object?>[], 'sources': <Object?>[]});
    }
    if (name == 'government-1995') {
      return decode({'territory_id': '', 'at': day, 'offices': <Object?>[]});
    }
    if (name == 'france-1995' || closed.contains(path.last)) {
      throw const ApiErrorResponse(
        status: 404,
        code: 'profile_unavailable',
        message: '',
      );
    }
    if (name == 'translations') return decode(translations);
    return decode(
      overrides['$name ${query['indicator']}'] ??
          overrides[name] ??
          fixture(name),
    );
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  late FakeClient client;
  late WorldController world;
  late ThemeController appearance;

  setUp(() => client = FakeClient());

  Future<void> start(
    WidgetTester tester, {
    Size size = const Size(1280, 900),
    ThemeSettings settings = const ThemeSettings(),
    String? view,
    List<Language> languages = const [Language.french],
  }) async {
    tester.view
      ..physicalSize = size
      ..devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    world = WorldController(
      WorldApi(client),
      today: DateTime.utc(2026, 12, 27),
    );
    appearance = ThemeController(themes: themes, settings: settings);
    final session = ApiSession(client);
    addTearDown(session.close);
    await tester.pumpWidget(
      WorldApp(
        // The application is opened again, not changed.
        key: UniqueKey(),
        themes: appearance,
        languages: LanguageController(offered: languages),
        session: session,
        world: world,
        view: view == null ? null : Uri.parse(view),
        site: Uri.parse('https://world.example/'),
      ),
    );
    await tester.pumpAndSettle();
  }

  /// Enters the line of a subject, and shows this subject alone, with its panel.
  Future<void> showTopic(WidgetTester tester, String name) async {
    Future<void> tap(Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    final topic = world.offered.firstWhere(
      (topic) => original(topic.name) == name,
    );
    await tap(
      find.descendant(
        of: find.byType(LinesBar),
        matching: find.text(topic.line.title),
      ),
    );
    final row = find.widgetWithText(ListRow, topic.name);
    if (row.evaluate().isEmpty) {
      await tap(find.widgetWithText(ListRow, topic.sector));
    }
    if (!world.isActive(topic)) await tap(row);
    if (topic.kind == TopicKind.page) return;
    for (final other in world.active) {
      if (other.code != topic.code) world.remove(other.code);
    }
    await tester.pumpAndSettle();
    await tap(find.bySemanticsLabel(texts.topicDetail(topic.name)));
  }

  /// Takes a subject off the map, from its label above the map.
  Future<void> removeTopic(WidgetTester tester, String name) async {
    await tester.ensureVisible(find.bySemanticsLabel('Retirer $name'));
    await tester.pumpAndSettle();
    await tester.tap(find.bySemanticsLabel('Retirer $name'));
    await tester.pumpAndSettle();
  }

  Future<void> openFrance(WidgetTester tester) async {
    await tester.tap(find.widgetWithText(ListRow, 'France'));
    await tester.pumpAndSettle();
  }

  testWidgets('France has its figures and sources in 1980 and 2020', (
    tester,
  ) async {
    await start(tester);
    await openFrance(tester);
    expect(find.text('65\u00A0269\u00A0154 personnes'), findsOneWidget);
    expect(find.text('67\u00A0601\u00A0110 personnes'), findsOneWidget);

    await tester.tap(find.text('1980'));
    await tester.pumpAndSettle();
    expect(find.text('53\u00A0731\u00A0387 personnes'), findsOneWidget);
    expect(find.text('55\u00A0274\u00A0184 personnes'), findsOneWidget);
    expect(find.text('65\u00A0269\u00A0154 personnes'), findsNothing);
    expect(find.text('Source : Insee'), findsOneWidget);
    expect(find.text('Source : World Bank'), findsOneWidget);
    expect(find.text('Population, 1er janvier 1980'), findsOneWidget);
    expect(find.text('Population, année 1980'), findsOneWidget);
  });

  testWidgets('the ballots of a chamber lead to the votes of each person', (
    tester,
  ) async {
    client.politics = true;
    await start(tester);
    await openFrance(tester);
    expect(find.text('Demonstration council'), findsOneWidget);
    expect(find.text('Scrutins du 10 mars 2020'), findsOneWidget);
    // Never shown as zero.
    expect(find.text('Décompte non publié'), findsOneWidget);

    Future<void> tap(Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    // The first one is the law.
    await tap(find.widgetWithText(ListRow, 'Budget 2020 (demo)').last);
    expect(find.text('Ben'), findsNothing);
    await tap(find.widgetWithText(ListRow, 'Reds'));
    expect(
      find.text('A déclaré ensuite avoir voulu voter : pour'),
      findsOneWidget,
    );
    await tap(find.widgetWithText(ListRow, 'Ada'));
    expect(find.textContaining('Derniers votes jusqu’au'), findsOneWidget);
    expect(client.requests, contains('votes'));
    // Only the main roles of that day, then all of them.
    expect(find.text('Councillor'), findsOneWidget);
    expect(
      find.text('Demo council · Demo valley · depuis : 26 mai 2019'),
      findsOneWidget,
    );
    expect(find.text('Mayor'), findsNothing);
    // The studies too, without a word on what the source does not say.
    expect(find.text('Demo school'), findsOneWidget);
    expect(
      find.text('Master, law · Class of 1994 · fin : 1994'),
      findsOneWidget,
    );
    expect(find.text('3 fonctions · 1 étude'), findsOneWidget);
    await tap(find.widgetWithText(ListRow, 'Toute la carrière'));
    expect(find.text('Études (1)'), findsOneWidget);
    expect(find.text('Fonctions principales (2)'), findsOneWidget);
    expect(
      find.text('Demo town · début : mars 2001, fin : 2008'),
      findsOneWidget,
    );
    // The last day is included.
    expect(
      find.text(
        'Demo budget committee · début : 1er juin 2019, fin : 31 janvier 2020',
      ),
      findsOneWidget,
    );
    expect(find.text('Licence : CC0 1.0'), findsOneWidget);
    Navigator.of(tester.element(find.text('Fonctions principales (2)'))).pop();
    await tester.pumpAndSettle();
    await tap(find.widgetWithText(ListRow, 'Intérêts déclarés'));
    expect(find.text('Demo Water Ltd'), findsOneWidget);
    expect(find.text('Director · depuis 05/2018'), findsOneWidget);
    expect(find.textContaining('ne prouve pas'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  group('the links between countries', () {
    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    Future<void> openIn1980(WidgetTester tester) async {
      await start(tester);
      await openFrance(tester);
      // Nothing is said when nothing is known.
      expect(find.text('Liens de ce pays'), findsNothing);
      await tester.tap(find.text('1980'));
      await tester.pumpAndSettle();
      expect(find.text('Liens de ce pays'), findsOneWidget);
    }

    Color? fill(WidgetTester tester, String label) => tester
        .widget<GeoMap>(find.byType(GeoMap))
        .features
        .firstWhere((feature) => feature.label == label)
        .color;

    testWidgets('give their values with their period and their source', (
      tester,
    ) async {
      await openIn1980(tester);
      // The year of the values is always said: it is not the one of the map.
      expect(
        find.text('2\u00A0500\u00A0\$\u00A0US · année 1979'),
        findsOneWidget,
      );
      expect(find.text('80\u00A0% du total'), findsOneWidget);
      expect(find.text('depuis le 1er janvier 1960'), findsOneWidget);
      expect(find.text('Liens inventés.'), findsOneWidget);
    });

    testWidgets('are drawn on the map in place of the indicator', (
      tester,
    ) async {
      await openIn1980(tester);
      const east = 'Allemagne de l\'Est';
      const west = 'Allemagne de l\'Ouest';
      final before = fill(tester, 'France');
      await tap(tester, find.text('Voir sur la carte').first);
      expect(find.text('France : Vend à, année 1979'), findsOneWidget);
      expect(fill(tester, 'France'), isNot(before));
      expect(fill(tester, east), isNot(fill(tester, west)));
      expect(fill(tester, west), isNot(fill(tester, 'France')));
      await tap(tester, find.text('Retirer de la carte'));
      expect(fill(tester, 'France'), before);

      // A partner opens, and nothing of the first country stays on the map.
      await tap(tester, find.text('Voir sur la carte').first);
      await tester.tap(find.bySemanticsLabel('Revenir à la liste'));
      await tester.pumpAndSettle();
      expect(fill(tester, 'France'), before);
    });

    testWidgets('an organization shows its members', (tester) async {
      await openIn1980(tester);
      await tap(tester, find.widgetWithText(ListRow, 'Union d\'exemple'));
      expect(client.requests.last, 'links organization 1980-01-01');
      expect(find.text('Union d\'exemple : Membres'), findsOneWidget);
      expect(find.text('2 pays'), findsOneWidget);
      expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
      await tap(tester, find.text('Revenir aux liens du pays'));
      expect(find.text('Vend à'), findsOneWidget);
    });

    testWidgets('a media leads to its owners, and back', (tester) async {
      Json answer(List<(String, String, String, String)> links) => {
        ...fixture('members'),
        'groups': [
          for (final (name, kind, partner, title) in links)
            {
              ...(fixture('members')['groups']! as List).first as Json,
              'kind': name,
              'theme': 'Médias',
              'name': name,
              'links': [
                {
                  ...((((fixture('members')['groups']! as List).first
                                  as Json)['links']!
                              as List)
                          .last
                      as Json),
                  'partner': {
                    'kind': kind,
                    'key': partner.toLowerCase(),
                    'name': partner,
                  },
                  'title': title,
                },
              ],
            },
        ],
      };
      client.overrides['links'] = answer([
        ('Médias', 'media', 'Gazette', 'Quotidien'),
      ]);
      client.overrides['links media'] = answer([
        ('Appartient à', 'person', 'Ann', '75 %'),
        ('Pays', 'territory', 'France', 'Quotidien'),
      ]);
      client.overrides['links person'] = answer([
        ('Possède', 'media', 'Gazette', '75 %'),
      ]);
      await openIn1980(tester);
      await tap(tester, find.widgetWithText(ListRow, 'Gazette'));
      expect(client.requests.last, 'links media 1980-01-01');
      expect(find.text('Appartient à'), findsOneWidget);
      expect(find.textContaining('75 %'), findsOneWidget);
      // One country alone would say nothing on the map.
      expect(world.links.drawn, isNull);
      await tap(tester, find.widgetWithText(ListRow, 'Ann'));
      expect(find.text('Possède'), findsOneWidget);
      await tap(tester, find.text('Revenir à Gazette'));
      expect(find.text('Appartient à'), findsOneWidget);
      // Coming back to a media by its owner does not make the way back longer.
      await tap(tester, find.widgetWithText(ListRow, 'Ann'));
      await tap(tester, find.widgetWithText(ListRow, 'Gazette'));
      await tap(tester, find.text('Revenir aux liens du pays'));
      expect(world.links.party, isNull);
      expect(find.widgetWithText(ListRow, 'Gazette'), findsOneWidget);
    });

    testWidgets('each fortune is shown with its own year', (tester) async {
      final group = (fixture('members')['groups']! as List).first as Json;
      final link = (group['links']! as List).last as Json;
      Json fortune(String name, int billions, int year) {
        Json day(int year) => {
          'earliest': '$year-01-01',
          'latest': '$year-01-01',
          'precision': 'day',
        };
        return {
          ...link,
          'partner': {'kind': 'person', 'key': name, 'name': name},
          'title': '',
          'value': billions * 1000000000,
          'period': {
            'from': day(year),
            'to': day(year + 1),
            'certainly_valid': false,
          },
        };
      }

      client.overrides['links'] = {
        ...fixture('members'),
        'groups': [
          {
            ...group,
            'kind': 'fortune',
            'theme': 'Fortunes',
            'name': 'Plus grosses fortunes',
            'unit': 'USD',
            'links': [fortune('Ann', 20, 1979), fortune('Bob', 15, 1977)],
          },
        ],
      };
      await openIn1980(tester);
      expect(find.text('Fortunes'), findsOneWidget);
      expect(find.textContaining(RegExp('20.*Md')), findsOneWidget);
      expect(find.text('année 1979'), findsOneWidget);
      expect(find.text('année 1977'), findsOneWidget);
      // Nothing is added up: 35 would mix two years.
      expect(find.textContaining(RegExp('35.*Md')), findsNothing);
    });

    testWidgets('a failure can be retried', (tester) async {
      await start(tester);
      await openFrance(tester);
      client.failure = const ApiUnreachable('test');
      world.links.open(world.openId!, DateTime.utc(1980));
      await tester.pumpAndSettle();
      expect(find.text('Liens non chargés'), findsOneWidget);
      client.failure = null;
      await tap(tester, find.text('Réessayer'));
      expect(find.text('Vend à'), findsOneWidget);
    });
  });

  testWidgets('a law shows what it does, its steps and its ballots', (
    tester,
  ) async {
    client.politics = true;
    await start(tester);
    await openFrance(tester);
    Future<void> tap(Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    expect(find.text('Textes en cours d’examen'), findsOneWidget);
    expect(find.text('Night buses (demo)'), findsOneWidget);
    await tap(find.textContaining('Loi n° 2020-1 · signée le 15 mars 2020'));
    expect(find.text('Ce que dit le résumé officiel'), findsOneWidget);
    expect(find.text('Article 3.'), findsOneWidget);
    expect(find.textContaining('ne donne pas la date'), findsNothing);
    // From the law to a ballot, then back to the text.
    expect(find.text('Ses scrutins (2)'), findsOneWidget);
    await tap(find.textContaining('10 mars 2020 · Demonstration council').last);
    expect(find.text('Reds'), findsOneWidget);
    await tap(find.widgetWithText(ListRow, 'Le texte voté'));
    expect(client.requests.last, 'text');
    expect(tester.takeException(), isNull);
  });

  group('the freshness of the sources', () {
    Json source(
      String code, {
      String? copiedOn,
      bool isLate = false,
      List<String> citations = const [],
      Map<String, String?> days = const {},
    }) => {
      'code': code,
      'name': 'Nom de $code',
      'read_at': '2026-12-30T10:00:00Z',
      'copied_on': copiedOn,
      'is_late': isLate,
      'citations': citations,
      'topics': [
        for (final MapEntry(key: topic, value: day) in days.entries)
          {'code': topic, 'name': 'Sujet $topic', 'last_day': day},
      ],
    };

    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    testWidgets('is beside the ballots and the laws, even in a window', (
      tester,
    ) async {
      client.politics = true;
      await start(tester);
      await openFrance(tester);
      // Each one has its own last day.
      const end = 'La source ne répondait pas à la dernière lecture';
      final ballots = find.text('Données jusqu’au 12 mars 2020 · $end');
      final laws = find.text('Données jusqu’au 15 mars 2020 · $end');
      expect(ballots, findsOneWidget);
      expect(laws, findsOneWidget);
      expect(find.text('Copie du 20 décembre 2026'), findsNWidgets(2));
      await tap(
        tester,
        find.widgetWithText(ListRow, 'Budget 2020 (demo)').last,
      );
      expect(ballots, findsNWidgets(2));
      expect(tester.takeException(), isNull);
    });

    testWidgets('is beside any figure, whatever its source', (tester) async {
      client.overrides['freshness'] = {
        'sources': [
          source(
            'insee-bilan-demographique-2023',
            days: {'indicator:population': '2020-12-31', 'other': '2024-12-31'},
          ),
          // It goes further than today: that is not a limit.
          source(
            'world-bank-sp.pop.totl',
            isLate: true,
            days: {'indicator:population': '2100-12-31'},
          ),
        ],
      };
      await start(tester);
      await openFrance(tester);
      expect(
        find.text('Données jusqu’à fin 2020 · Source lue le 30 décembre 2026'),
        findsOneWidget,
      );
      expect(find.text('Source lue le 30 décembre 2026'), findsOneWidget);
      expect(find.text('En retard'), findsOneWidget);
      expect(find.textContaining('Copie du'), findsNothing);
    });

    testWidgets('is beside the borders and the points, known by their text', (
      tester,
    ) async {
      const points = "Archives d'exemple";
      client.overrides['freshness'] = {
        'sources': [
          source(
            'atlas',
            copiedOn: '2026-12-20',
            citations: [
              'Old atlas',
              'Hand-drawn demonstration outline, not a real border',
            ],
          ),
          // Two sources share a text: each one says its name.
          source('places', citations: [points]),
          source('towns', citations: [points]),
          source('other', citations: ['Something else']),
        ],
      };
      await start(tester);
      await showTopic(tester, 'Épidémie');
      await tap(tester, find.bySemanticsLabel('À propos de la carte'));
      expect(find.text('Copie du 20 décembre 2026'), findsOneWidget);
      expect(find.text('Sources des repères « Épidémie » :'), findsOneWidget);
      for (final code in ['places', 'towns']) {
        expect(
          find.text('Nom de $code : Source lue le 30 décembre 2026'),
          findsOneWidget,
        );
      }
      expect(find.textContaining('Nom de other'), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('says nothing when it is not known', (tester) async {
      client.missing.add('freshness');
      await start(tester);
      await openFrance(tester);
      expect(find.text('Source : Insee'), findsOneWidget);
      expect(find.textContaining('Source lue'), findsNothing);
      expect(find.byType(Failure), findsNothing);
    });

    test('gives a day for each topic when there are few', () {
      String? known(Map<String, String?> days) => formatLastKnown(
        Freshness.fromJson(source('x', days: days)),
        today: DateTime.utc(2027),
      );
      expect(known({}), isNull);
      expect(known({'a': null}), isNull);
      expect(
        known({'a': '2026-12-12', 'b': '2026-12-19'}),
        'Sujet b jusqu’au 19 décembre 2026 · Sujet a jusqu’au 12 décembre 2026',
      );
      expect(
        known({'a': '2026-12-19', 'b': '2026-12-19'}),
        'Données jusqu’au 19 décembre 2026',
      );
      expect(
        known({
          for (var day = 11; day < 16; day++) 'topic $day': '2026-12-$day',
        }),
        'Données jusqu’au 15 décembre 2026',
      );
    });
  });

  testWidgets('a law without a known day of application says so', (
    tester,
  ) async {
    final text = fixture('text');
    client
      ..politics = true
      ..overrides['text'] = {
        ...text,
        'summary': '',
        'steps': [
          for (final step in text['steps']! as List<Object?>)
            if ((step! as Json)['kind'] != 'in_force') step,
        ],
      };
    await start(tester);
    await openFrance(tester);
    final law = find.textContaining('Loi n° 2020-1');
    await tester.ensureVisible(law);
    await tester.pumpAndSettle();
    await tester.tap(law);
    await tester.pumpAndSettle();
    expect(find.textContaining('ne donne pas la date'), findsOneWidget);
    expect(find.textContaining('ne publie pas de résumé'), findsOneWidget);
  });

  testWidgets('nothing is said of a career that is not known', (tester) async {
    client
      ..politics = true
      ..overrides['career'] = {'roles': <Object?>[]};
    await start(tester);
    await openFrance(tester);
    for (final label in ['Budget 2020 (demo)', 'Reds', 'Ada']) {
      final row = find.widgetWithText(ListRow, label).last;
      await tester.ensureVisible(row);
      await tester.pumpAndSettle();
      await tester.tap(row);
      await tester.pumpAndSettle();
    }
    expect(find.textContaining('Derniers votes jusqu’au'), findsOneWidget);
    expect(find.textContaining('Fonctions'), findsNothing);
    expect(find.text('Toute la carrière'), findsNothing);
  });

  testWidgets('a sitting shows its agenda and its report', (tester) async {
    client.politics = true;
    await start(tester);
    await openFrance(tester);
    // The source only gives the day of the second one.
    expect(find.textContaining('mercredi 11 mars · '), findsOneWidget);
    final row = find.widgetWithText(ListRow, 'First sitting (demo)');
    await tester.ensureVisible(row);
    await tester.pumpAndSettle();
    await tester.tap(row);
    await tester.pumpAndSettle();
    expect(find.text('• Questions'), findsOneWidget);
    expect(find.text('I support this budget.'), findsOneWidget);
    expect(find.text('Lire la suite'), findsNothing);
  });

  testWidgets('France has its leaders in 1980 and 2020', (tester) async {
    await start(tester);
    await openFrance(tester);
    expect(find.text('Emmanuel Macron'), findsOneWidget);
    expect(find.text('depuis le 14 mai 2017'), findsOneWidget);

    await tester.tap(find.text('1980'));
    await tester.pumpAndSettle();
    expect(find.text('Emmanuel Macron'), findsNothing);
    expect(find.text('Valéry Giscard d\'Estaing'), findsOneWidget);
    expect(find.text('du 27 mai 1974 au 21 mai 1981'), findsOneWidget);
    expect(find.text('Membres du gouvernement'), findsOneWidget);
    expect(
      find.text('Ministre de l\'Intérieur · du 30 mars 1977 au 22 mai 1981'),
      findsOneWidget,
    );
  });

  testWidgets('a leader leads to a career, when one is known', (tester) async {
    client.overrides['votes'] = {...fixture('votes'), 'votes': <Object?>[]};
    await start(tester);
    await openFrance(tester);
    // Nothing is known of this one: the line does not promise a career.
    final macron = find.widgetWithText(ListRow, 'Emmanuel Macron');
    expect(tester.widget<ListRow>(macron).onTap, isNull);

    await tester.tap(find.text('1980'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ListRow, 'Valéry Giscard d\'Estaing'));
    await tester.pumpAndSettle();
    expect(client.requests, contains('career 1980-01-01'));
    expect(find.text('Toute la carrière'), findsOneWidget);
    expect(find.text('Source du mandat : Décrets (démonstration)'), findsOne);
    // No word on votes when there are none.
    expect(find.textContaining('Derniers votes'), findsNothing);
    await tester.tap(find.text('Toute la carrière'));
    await tester.pumpAndSettle();
    expect(find.text('Fonctions principales (2)'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('France has its flag, with its dates and its credit', (
    tester,
  ) async {
    await start(tester);
    await openFrance(tester);
    expect(client.requests, contains('emblems 2020-01-01'));
    expect(find.text('Drapeau'), findsOneWidget);
    expect(find.text('Du 27 mai 1974 au 13 juillet 2020'), findsOneWidget);
    // A coat of arms is never called a flag, and its doubts are said.
    expect(find.text('Blason non officiel'), findsOneWidget);
    expect(find.textContaining('Dates inconnues'), findsOneWidget);
    expect(find.text('Image : WorldInContext, CC0'), findsNWidgets(2));
    expect(find.textContaining('nazi'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  /// The addresses of the links to Wikidata and Wikipedia.
  List<String> items(WidgetTester tester) => [
    for (final link in tester.widgetList<SourceLink>(find.byType(SourceLink)))
      if (link.url.contains('wikidata.org')) link.url,
  ];

  const article =
      'https://www.wikidata.org/wiki/Special:GoToLinkedPage/'
      'frwiki,enwiki,dewiki,eswiki,itwiki,plwiki,ptwiki,nlwiki,ruwiki/';

  testWidgets('a territory leads to Wikipedia and to its Wikidata item', (
    tester,
  ) async {
    await start(tester);
    await openFrance(tester);
    expect(client.requests, contains('wikidata 2020-01-01'));
    expect(find.text('Wikipédia'), findsOneWidget);
    expect(items(tester), [
      '${article}Q142',
      'https://www.wikidata.org/wiki/Q142',
    ]);
  });

  testWidgets('a territory without a known item has no link', (tester) async {
    client.overrides['wikidata'] = {...fixture('wikidata'), 'wikidata': null};
    await start(tester);
    await openFrance(tester);
    expect(items(tester), isEmpty);
    expect(find.text('Wikipédia'), findsNothing);
  });

  testWidgets('only the number of an item leads to Wikidata', (tester) async {
    const page = 'https://example.org/page';
    Future<List<String>> shown(String? item, String page) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: WorkspaceThemes.atlas.data(Brightness.light),
          home: ItemLinks(item, page: page),
        ),
      );
      return [
        for (final link in tester.widgetList<SourceLink>(
          find.byType(SourceLink),
        ))
          link.url,
      ];
    }

    for (final other in [null, '', 'P1', 'Q0', 'M0123', 'Q1/../x']) {
      expect(await shown(other, page), [page], reason: '$other');
      expect(await shown(other, ''), isEmpty, reason: '$other');
    }
    // The page that the source gives is not said twice.
    const item = 'https://www.wikidata.org/wiki/Q7186';
    expect(await shown('Q7186', item), ['${article}Q7186', item]);
    expect(await shown('Q7186', page), ['${article}Q7186', item, page]);
  });

  testWidgets('a restricted symbol is put in its context', (tester) async {
    final json = fixture('emblems');
    final flag = (json['emblems']! as List<Object?>).first! as Json;
    (flag['image']! as Json)
      ..['restrictions'] = ['insignia', 'nazi']
      ..['author'] = '';
    client.overrides['emblems'] = json;
    await start(tester);
    await openFrance(tester);
    expect(find.textContaining('document historique'), findsOneWidget);
    expect(find.text('Image : auteur non indiqué, CC0'), findsOneWidget);
  });

  testWidgets('a flag is enough to open a territory', (tester) async {
    final map = fixture('map-2020');
    final germany = (map['features']! as List<Object?>).last! as Json;
    (germany['properties']! as Json)['open_domains'] = ['emblems'];
    client.overrides['map-2020'] = map;
    await start(tester);
    expect(find.text('Drapeau connu'), findsOneWidget);
    await tester.tap(find.widgetWithText(ListRow, 'Allemagne'));
    await tester.pumpAndSettle();
    expect(find.text('Drapeau'), findsOneWidget);
  });

  testWidgets('nothing is said when no flag is known', (tester) async {
    client.overrides['emblems'] = {
      ...fixture('emblems'),
      'emblems': <Object?>[],
    };
    await start(tester);
    await openFrance(tester);
    expect(find.textContaining('Drapeau'), findsNothing);
    expect(find.byType(Image), findsNothing);
  });

  testWidgets('two possible leaders are explained', (tester) async {
    await start(tester);
    await openFrance(tester);
    // In 2020 one source only knows the year of the change.
    expect(find.text('Édouard Philippe'), findsOneWidget);
    expect(find.text('de 2020 à 2022 · date incertaine'), findsOneWidget);
    expect(find.textContaining('Plusieurs personnes'), findsOneWidget);
  });

  testWidgets('a large government is shortened', (tester) async {
    final json = fixture('government-2020');
    final office = (json['offices']! as List<Object?>).last! as Json;
    final holder = (office['holders']! as List<Object?>).single! as Json;
    office['holders'] = [
      for (var i = 1; i <= 7; i++) {...holder, 'name': 'Ministre $i'},
    ];
    client.overrides['government-2020'] = json;
    await start(tester);
    await openFrance(tester);
    expect(find.text('Ministre 5'), findsOneWidget);
    expect(find.text('Ministre 6'), findsNothing);
    final more = find.text('Afficher les 7');
    await tester.ensureVisible(more);
    await tester.tap(more);
    await tester.pumpAndSettle();
    expect(find.text('Ministre 7'), findsOneWidget);
  });

  testWidgets('a territory with leaders only opens without figures', (
    tester,
  ) async {
    final map = fixture('map-2020');
    final feature = (map['features']! as List<Object?>).first! as Json;
    final properties = feature['properties']! as Json;
    properties['open_domains'] = ['government'];
    properties['opens_profile'] = false;
    properties['figure'] = null;
    (properties['coverage']! as Json)
      ..['status'] = 'unavailable'
      ..['capabilities'] = <String>[];
    client.overrides['map-2020'] = map;
    await start(tester);
    expect(find.textContaining('Dirigeants connus'), findsOneWidget);
    await openFrance(tester);
    expect(find.text('Emmanuel Macron'), findsOneWidget);
  });

  testWidgets(
    'an indicator added in the back office is shown like the others',
    (tester) async {
      addLifeExpectancy(client);
      await start(tester);
      Color? fill(String label) => tester
          .widget<GeoMap>(find.byType(GeoMap))
          .features
          .firstWhere((feature) => feature.label == label)
          .color;
      final before = fill('France');
      await showTopic(tester, 'Espérance de vie');
      expect(client.requests.last, 'map 2020-01-01 life');
      expect(world.day, DateTime.utc(2020));

      // The scale of the administrator, and a gap that is not a low figure.
      expect(find.text('60'), findsOneWidget);
      expect(find.text('70,5'), findsOneWidget);
      expect(find.text('82,3'), findsOneWidget);
      final tokens = ThemeTokens.of(tester.element(find.byType(GeoMap)));
      final scale = ColorScale(
        tokens.palette,
        limits: [60, 70.5],
        high: const Color(0xFF2E9E5B),
      );
      expect(fill('France'), scale.colors.last);
      expect(fill('France'), isNot(before));
      expect(fill('Allemagne'), MapStyle.from(tokens).land);
      expect(find.textContaining('1 territoire sans chiffre'), findsOneWidget);

      await openFrance(tester);
      expect(find.text('82,3\u00A0ans'), findsOneWidget);
      expect(find.text('Valeur publiée : 82,26'), findsOneWidget);
      expect(find.text('À la naissance.'), findsOneWidget);
      // The others are one line each, and lead to their details.
      final other = find.widgetWithText(ListRow, 'Population');
      await tester.ensureVisible(other);
      await tester.pumpAndSettle();
      await tester.tap(other);
      await tester.pumpAndSettle();
      expect(world.indicator!.code, 'population');
      expect(find.text('Référence · Source officielle'), findsOneWidget);
      expect(find.widgetWithText(ListRow, 'Espérance de vie'), findsOneWidget);
    },
  );

  testWidgets('the indicators are in their line, by sector', (tester) async {
    addLifeExpectancy(client);
    await start(tester);
    // The progress does not count life expectancy yet: it is there all the same.
    await showTopic(tester, 'Espérance de vie');
    expect(world.indicator!.code, 'life');
    expect(find.text('Espérance de vie (ans)'), findsOneWidget);
    await tester.tap(find.widgetWithText(ActionButton, 'Société'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(ListRow, 'Population'), findsOneWidget);
    expect(
      find.descendant(
        of: find.widgetWithText(ListRow, 'Santé'),
        matching: find.byIcon(AppIcons.health),
      ),
      findsOneWidget,
    );
  });

  group('the lines', () {
    List<MapMark> marks(WidgetTester tester) =>
        tester.widget<GeoMap>(find.byType(GeoMap)).marks;
    Finder line(Line line) => find.descendant(
      of: find.byType(LinesBar),
      matching: find.text(line.title),
    );

    testWidgets('a name shows one line alone', (tester) async {
      await start(tester);
      expect(
        [for (final one in world.active) one.code],
        ['indicator:population'],
      );
      await tester.tap(line(Line.culture));
      await tester.pumpAndSettle();
      expect(
        [for (final one in world.active) one.code],
        ['heritage:world-heritage'],
      );
      expect(find.byType(LinePanel), findsOneWidget);
      // The figures of the other line no longer colour the map.
      expect(find.textContaining('Chiffres :'), findsNothing);
      await tester.tap(line(Line.geography));
      await tester.pumpAndSettle();
      expect(world.layers, isEmpty);
      expect(world.colour!.code, 'borders');
      expect(
        find.widgetWithText(ListRow, 'Régions et départements'),
        findsOneWidget,
      );
    });

    testWidgets('a plus crosses several of them on the same map', (
      tester,
    ) async {
      await start(tester);
      for (final line in [Line.politics, Line.culture, Line.networks]) {
        await tester.tap(
          find.bySemanticsLabel('Ajouter ${line.title} à la carte'),
        );
        await tester.pumpAndSettle();
      }
      // The colour of the first one stays under the marks of the others.
      expect(
        [for (final one in world.active) one.code],
        [
          'indicator:population',
          'institutions',
          'heritage:world-heritage',
          'infrastructure:power-plants',
        ],
      );
      expect(find.textContaining('Chiffres :'), findsOneWidget);
      expect(find.textContaining('réunit plusieurs sujets'), findsOneWidget);
      expect(
        {for (final mark in marks(tester)) mark.color},
        {Line.politics.color, Line.culture.color, Line.networks.color},
      );

      // A mark opens what it is about, whatever the panel shows.
      final site = marks(tester)
          .firstWhere((mark) => mark.id.startsWith('heritage'));
      tester.widget<GeoMap>(find.byType(GeoMap)).onMarkSelected!(site.id);
      await tester.pumpAndSettle();
      expect(world.focus!.topic.code, 'heritage:world-heritage');
      expect(find.text(site.label), findsWidgets);

      // What is at the same point is in a list.
      tester.widget<GeoMap>(find.byType(GeoMap)).onPlaceSelected!([
        marks(tester).firstWhere((mark) => mark.id.startsWith('infra')),
        site,
      ]);
      await tester.pumpAndSettle();
      expect(find.text('2 repères à cet endroit'), findsOneWidget);
      await tester.tap(
        find.descendant(
          of: find.byType(Dialog),
          matching: find.text(site.label),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byType(Dialog), findsNothing);
      expect(world.focus!.topic.code, 'heritage:world-heritage');

      // All of them follow the day.
      client.requests.clear();
      world.goTo(DateTime.utc(1980));
      await tester.pumpAndSettle();
      expect(
        client.requests,
        containsAll([
          'institutions 1980-01-01',
          'heritage 1980-01-01 world-heritage',
          'infrastructures 1980-01-01 power-plants',
        ]),
      );

      await tester.tap(find.bySemanticsLabel('Retirer Politique de la carte'));
      await tester.pumpAndSettle();
      expect(world.layerFor('institutions'), isNull);
      expect(world.layers, hasLength(2));
      await tester.tap(find.text('Tout effacer'));
      await tester.pumpAndSettle();
      expect(world.active, isEmpty);
      expect(marks(tester), isEmpty);
    });

    testWidgets('several subjects of a line are together', (tester) async {
      await start(tester);
      await tester.tap(line(Line.networks));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(ListRow, 'Transports et réseaux'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(ListRow, 'Routes'));
      await tester.pumpAndSettle();
      expect(world.layers, hasLength(2));
      expect(marks(tester), isNotEmpty);
      expect(tester.widget<GeoMap>(find.byType(GeoMap)).lines, isNotEmpty);
      await tester.tap(find.widgetWithText(ListRow, 'Routes'));
      await tester.pumpAndSettle();
      expect(world.layers, hasLength(1));
    });

    testWidgets('a territory of the map opens beside the subjects', (
      tester,
    ) async {
      await start(tester);
      await tester.tap(line(Line.culture));
      await tester.pumpAndSettle();
      final france = world.map.value!.territories.first;
      tester.widget<GeoMap>(find.byType(GeoMap)).onSelected(france.id);
      await tester.pumpAndSettle();
      expect(world.openId, france.id);
      expect(world.menu, isNull);
      expect(world.layers, hasLength(1));
    });

    testWidgets('a subject is found by its name in any line', (tester) async {
      await start(tester);
      await tester.tap(line(Line.history));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.widgetWithText(
          TextField,
          'Trouver un sujet dans toutes les lignes',
        ),
        'monument',
      );
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(ListRow, 'Monuments'));
      await tester.pumpAndSettle();
      expect(world.layerFor('heritage:monument'), isNotNull);
      // What was there stays.
      expect(world.hasActive(Line.history), isTrue);
    });

    testWidgets('they wait for their subjects, and can be asked again', (
      tester,
    ) async {
      client.missing.add('topics');
      await start(tester);
      await tester.tap(line(Line.culture));
      await tester.pumpAndSettle();
      expect(find.text('Chargement impossible'), findsOneWidget);
      client.missing.clear();
      await tester.tap(find.text('Réessayer'));
      await tester.pumpAndSettle();
      expect(world.layerFor('heritage:world-heritage'), isNotNull);
    });

    testWidgets('they fit a phone', (tester) async {
      await start(tester, size: const Size(390, 844));
      await tester.tap(line(Line.history));
      await tester.pumpAndSettle();
      expect(find.byType(LinePanel), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('a profile says where the territory stands', (tester) async {
    addLifeExpectancy(client);
    client.overrides['ranks'] = {
      ...fixture('ranks'),
      'ranks': [
        {'indicator': 'population', 'rank': 1, 'among': 2, 'tied': 0},
        {'indicator': 'life', 'rank': 4, 'among': 196, 'tied': 2},
      ],
    };
    await start(tester);
    await openFrance(tester);
    expect(client.requests, contains('ranks 2020-01-01'));
    expect(
      find.text('1er sur 2, du chiffre le plus élevé au plus bas.'),
      findsOneWidget,
    );
    expect(find.textContaining('4e ex æquo sur 196 · '), findsOneWidget);
    expect(find.textContaining('n’est pas toujours le meilleur'), findsOne);
  });

  testWidgets(
    'the territories can be ranked, without those that have no figure',
    (tester) async {
      final map = fixture('map-2020');
      final features = map['features']! as List<Object?>;
      final france = features.first! as Json;
      Json copy(String name, String? value) {
        final properties = france['properties']! as Json;
        return {
          ...france,
          'properties': {
            ...properties,
            'territory_id': name,
            'names': [name],
            'figure': value == null
                ? null
                : {...properties['figure']! as Json, 'value': value},
          },
        };
      }

      client.overrides['map-2020'] = {
        ...map,
        'features': [
          copy('Albanie', null),
          copy('Brésil', '9'),
          copy('Chili', '200'),
          copy('Danemark', '10.5'),
          copy('Espagne', '10.50'),
        ],
      };
      await start(tester);
      List<String> names() => [
        for (final row in tester.widgetList<ListRow>(find.byType(ListRow)))
          row.label,
      ];
      expect(names(), ['Albanie', 'Brésil', 'Chili', 'Danemark', 'Espagne']);
      await tester.tap(find.text('Classer du plus élevé au plus bas'));
      await tester.pumpAndSettle();
      expect(names(), ['Chili', 'Danemark', 'Espagne', 'Brésil', 'Albanie']);
      expect(find.text('1er'), findsOneWidget);
      expect(find.text('2e'), findsNWidgets(2));
      expect(find.text('3e'), findsNothing);
      expect(find.text('4e'), findsOneWidget);
      expect(find.text('5e'), findsNothing);
    },
  );

  testWidgets('a total is shown with what it is made of', (tester) async {
    addLifeExpectancy(client);
    final profile = client.overrides['france-2020']!;
    final life = (profile['indicators']! as List<Object?>).last! as Json;
    final figures = life['figures']! as List<Object?>;
    final total = figures.single! as Json;
    for (final (code, value) in [('M', '20.1'), ('F', '62.1'), ('X', '0')]) {
      figures.add({
        ...total,
        'value': value,
        'dimensions': {'sex': code},
      });
    }
    await start(tester);
    await openFrance(tester);
    // One line for the total: the parts are not other figures of the indicator.
    final other = find.widgetWithText(ListRow, 'Espérance de vie');
    expect(
      find.descendant(of: other, matching: find.text('82,3\u00A0ans')),
      findsOneWidget,
    );
    await tester.ensureVisible(other);
    await tester.pumpAndSettle();
    await tester.tap(other);
    await tester.pumpAndSettle();
    expect(find.textContaining('Répartition'), findsOneWidget);
    expect(find.textContaining('séries différentes'), findsNothing);
    final women = find.text('Femmes'), men = find.text('Hommes');
    expect(tester.getTopLeft(women).dy, lessThan(tester.getTopLeft(men).dy));
    expect(find.text('62,1\u00A0ans'), findsOneWidget);
    // A value named after the application started keeps its code.
    expect(find.text('X'), findsOneWidget);
    expect(find.textContaining('la somme peut différer un peu'), findsOne);

    (figures[2]! as Json)['value'] = '10';
    await tester.pumpWidget(const SizedBox());
    await start(tester);
    world.chooseIndicator(world.indicatorOf('life')!);
    await openFrance(tester);
    expect(find.textContaining('inférieure au total'), findsOneWidget);
  });

  testWidgets('without any published indicator the borders stay', (
    tester,
  ) async {
    client.overrides['indicators'] = {'indicators': <Object?>[]};
    final map = fixture('map-2020');
    (map['context']! as Json)
      ..['indicator'] = null
      ..['figure_sources'] = <Object?>[];
    client.overrides['map-2020'] = map;
    await start(tester);
    expect(client.requests.last, 'map 2020-01-01');
    expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
    expect(find.text('À ouvrir'), findsOneWidget);
  });

  testWidgets('an indicator that is no longer published is replaced', (
    tester,
  ) async {
    addLifeExpectancy(client);
    await start(tester);
    client.failure = const ApiErrorResponse(
      status: 404,
      code: 'unknown_indicator',
      message: '',
    );
    world.chooseIndicator(world.indicators.last);
    await tester.pumpAndSettle();
    client
      ..failure = null
      ..overrides.clear();
    await tester.tap(find.text('Réessayer'));
    await tester.pumpAndSettle();
    expect(world.indicator!.code, 'population');
    expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
  });

  testWidgets('a territory without a profile cannot be opened', (tester) async {
    await start(tester);
    await tester.tap(find.widgetWithText(ListRow, 'Allemagne'));
    await tester.pumpAndSettle();
    expect(world.openId, isNull);
    expect(client.requests, [
      'topics',
      'freshness',
      'queries',
      'indicators',
      'timeline  population',
      'map 2020-01-01 population',
    ]);
  });

  /// The field of the general search.
  final searched = find.descendant(
    of: find.byType(SearchWindow),
    matching: find.byType(TextField),
  );

  Json result(String kind, String key, String name, {Object? map}) => {
    ...(fixture('search')['results']! as List<Object?>).last! as Json,
    'kind': kind,
    'key': key,
    'name': name,
    'detail': '',
    'map': map,
  };

  /// One result of each kind, and one that this version does not know.
  final found = {
    'at': '2020-01-01',
    'results': [
      result(
        'country',
        '851a7847-a947-4788-828a-e200b9cc543e',
        'France',
        map: {'perspective': 'demo', 'entered': <Object?>[]},
      ),
      result('company', 'company-1', 'Durand Alimentation'),
      result('person', 'demo/0', 'Ada'),
      result('person', 'wikidata/P1', 'Ada Exemple'),
      result('creation', 'C4', 'Carnet sans date'),
      result('law', 'demo-council/t1', 'Budget 2020'),
      result('city', 'city-1', 'Atlantide'),
      result('planet', 'mars', 'Mars'),
    ],
    'kinds': [
      {'kind': 'country', 'total': 1},
      {'kind': 'company', 'total': 1200},
      {'kind': 'planet', 'total': 1},
    ],
  };

  group('the search', () {
    setUp(() => client.politics = true);

    Future<void> look(WidgetTester tester, String text) async {
      await tester.tap(find.bySemanticsLabel('Rechercher'));
      await tester.pumpAndSettle();
      await tester.enterText(searched, text);
      await tester.pumpAndSettle(const Duration(milliseconds: 300));
    }

    testWidgets('finds every kind of things, with their period', (
      tester,
    ) async {
      for (final kind in ['france', 'government']) {
        client.overrides['$kind-1990'] = fixture('$kind-1980');
      }
      await start(tester);
      await look(tester, 'd');
      expect(client.requests, isNot(contains(startsWith('search'))));
      expect(find.textContaining('Le début d’un nom suffit'), findsOneWidget);
      await tester.enterText(searched, 'de');
      await tester.pumpAndSettle(const Duration(milliseconds: 300));
      expect(find.text('Pays · de 1949 à 1990'), findsNWidgets(2));
      expect(find.text('Lieu de pouvoir · Nouveau palais, FR'), findsOneWidget);

      // A country that no longer exists opens on a day when it did.
      await tester.tap(find.widgetWithText(ListRow, 'Allemagne de l\'Est'));
      await tester.pumpAndSettle();
      expect(world.day, DateTime.utc(1990, 10, 2));
      expect(world.openId, '71c8d653-1b5d-48f8-9a68-87cb49c3bfdc');
      expect(searched, findsNothing);
    });

    testWidgets('keeps one kind, and ignores those nobody can open', (
      tester,
    ) async {
      client.overrides['search'] = found;
      await start(tester);
      await look(tester, 'fra');
      expect(find.text('Mars'), findsNothing);
      await tester.tap(find.text('Sociétés (1\u00A0200)'));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'search 2020-01-01 fra company');
      expect(find.textContaining('premiers sont affichés'), findsOneWidget);
      await tester.tap(find.text('Tout'));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'search 2020-01-01 fra');
      // It is on no map: it cannot be opened.
      expect(find.text('Ville ou commune · absent des cartes'), findsOneWidget);
      expect(
        tester.widget<ListRow>(find.widgetWithText(ListRow, 'Atlantide')).onTap,
        isNull,
      );
    });

    testWidgets('opens a person and a law', (tester) async {
      client.overrides['search'] = found;
      await start(tester, size: const Size(390, 844));
      await look(tester, 'xx');
      for (final (name, opened) in [
        ('Ada', 'votes'),
        ('Ada Exemple', 'biography'),
        ('Carnet sans date', 'creation'),
        ('Budget 2020', 'text'),
      ]) {
        final row = find.widgetWithText(ListRow, name);
        await tester.ensureVisible(row);
        await tester.tap(row);
        await tester.pumpAndSettle();
        expect(client.requests, contains(startsWith(opened)));
        await tester.tap(find.bySemanticsLabel('Fermer').last);
        await tester.pumpAndSettle();
      }
      expect(searched, findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('a country keeps the colour and the subjects of the map', (
      tester,
    ) async {
      client.overrides['search'] = found;
      await start(tester);
      await showTopic(tester, 'Monuments');
      await look(tester, 'fra');
      // The key that ends the text opens the best one.
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(world.openId, '851a7847-a947-4788-828a-e200b9cc543e');
      expect(world.layerFor('heritage:monument'), isNotNull);
    });

    testWidgets('says that nothing has this name, and can be asked again', (
      tester,
    ) async {
      client.overrides['search'] = {
        'at': '2020-01-01',
        'results': <Object?>[],
        'kinds': <Object?>[],
      };
      client.missing.add('search');
      await start(tester);
      await look(tester, 'zz');
      expect(find.text('Chargement impossible'), findsOneWidget);
      client.missing.clear();
      await tester.tap(find.text('Réessayer'));
      await tester.pumpAndSettle();
      expect(find.text('Rien ne porte ce nom.'), findsOneWidget);
    });
  });

  group('the address', () {
    const france = '851a7847-a947-4788-828a-e200b9cc543e';
    const start2020 = '/map?day=2020-01-01&borders=demo';
    const map2020 = '$start2020&color=indicator:population';

    /// The history of the browser.
    late List<String> history;
    String address() => Uri.decodeFull(history.last);

    setUp(() {
      client.politics = true;
      history = ['/'];
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(SystemChannels.navigation, (call) async {
            if (call.method == 'routeInformationUpdated') {
              final update = call.arguments as Map<Object?, Object?>;
              if (update['replace']! as bool) history.removeLast();
              history.add(update['uri']! as String);
            }
            return null;
          });
    });

    Future<void> open(WidgetTester tester, String address) async {
      await TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .handlePlatformMessage(
            'flutter/navigation',
            const JSONMethodCodec().encodeMethodCall(
              MethodCall('pushRouteInformation', {
                'location': address,
                'state': null,
              }),
            ),
            (_) {},
          );
      await tester.pumpAndSettle();
    }

    Future<void> goBack(WidgetTester tester) {
      history.removeLast();
      return open(tester, history.last);
    }

    testWidgets('follows each step, and goes back', (tester) async {
      await start(tester);
      // The start is not a step to come back to.
      expect(history, [map2020]);
      await openFrance(tester);
      expect(history, [map2020, '$map2020&place=$france']);
      world.goTo(DateTime.utc(1980));
      await tester.pumpAndSettle();
      final in1980 = '$map2020&place=$france'.replaceAll('2020-', '1980-');
      expect(history, [map2020, in1980]);
      world.showRace();
      await tester.pumpAndSettle();
      expect(history.length, 3);
      expect(address(), startsWith('/race?'));

      await goBack(tester);
      expect(history, [map2020, in1980]);
      expect(world.race.shown, isFalse);
      expect(find.text('Au 1er janvier 1980'), findsOneWidget);
      await goBack(tester);
      expect(history, [map2020]);
      expect(world.openId, isNull);
      expect(world.day, DateTime.utc(2020));
    });

    testWidgets('opens the same view again, page after page', (tester) async {
      await start(tester);
      final views = <String>[];
      Future<void> keep(void Function() change) async {
        change();
        await tester.pumpAndSettle();
        views.add(history.last);
      }

      await openFrance(tester);
      await keep(() {});
      await keep(() => world.enterLine(Line.politics));
      await keep(() => world.reveal('elections'));
      await keep(() {
        world
          ..close()
          ..removeAll()
          ..goTo(DateTime.utc(1980))
          ..add(world.topicOf('companies')!)
          ..add(world.topicOf('public-works')!)
          ..reveal('public-works');
        world.focus!.filter = 'école & route';
      });
      await keep(() {
        world
          ..add(world.topicOf('people:arts')!)
          ..reveal('people:arts');
        world.focus!.filter = 'all-birth';
      });
      await keep(() => world.reveal('companies'));
      await keep(() {
        final layer = world.focus! as CompaniesLayer;
        layer.open(layer.controller.companies.value!.companies.first.id);
      });
      expect(views.last, contains('&mark='));
      await keep(() => world.focus!.lookIn(world.map.value!.territories.first));
      expect(views.last, contains('&around='));
      await keep(world.showRace);
      await keep(() => world.race.goTo(world.race.race.value!.first));
      await keep(() => world.showProgress());
      await keep(() => world.progress.choose(france));
      await keep(world.showHemicycle);
      expect(views.last, contains('&ballot='));
      await keep(() => world.hemicycle.colour(byGroup: true));
      await keep(world.showNetwork);
      await keep(() {
        world.network
          ..chooseKind(null)
          ..lookAt(world.network.part!.organizations.first);
      });
      expect(views.last, contains('&node=organization:'));
      await keep(world.showFront);

      for (final view in views) {
        history = ['/'];
        await start(tester, view: view);
        expect(history, [view]);
        expect(world.address.toString(), view);
      }
      // The same, without starting again.
      for (final view in views.reversed) {
        history.add(view);
        await open(tester, view);
        expect(history.last, view);
        expect(world.address.toString(), view);
      }
      expect(tester.takeException(), isNull);
    });

    testWidgets('opens what is inside a territory, with its name', (
      tester,
    ) async {
      final view = '$start2020&within=$france:regions&color=none';
      await start(tester, view: view);
      expect(client.requests, contains('map 2020-01-01 population $france'));
      expect(find.text('France au 1er janvier 2020'), findsOneWidget);
      expect(history, [view]);
      world.leave();
      await tester.pumpAndSettle();
      expect(history, [view, '$start2020&color=none']);
    });

    testWidgets('opens a ballot and a law above any page', (tester) async {
      await start(tester, view: '$map2020&window=ballot:an/1');
      expect(client.requests, contains('ballots'));
      expect(find.text('Scrutin'), findsOneWidget);
      expect(history, ['$map2020&window=ballot:an/1']);

      await tester.tap(find.bySemanticsLabel('Fermer'));
      await tester.pumpAndSettle();
      expect(history.last, map2020);

      await open(tester, '$map2020&window=text:an/PJL-1');
      expect(find.text('Texte de loi'), findsOneWidget);
      await open(tester, map2020);
      expect(find.text('Texte de loi'), findsNothing);

      // An address has the code of a person: the API says the name.
      await open(tester, '$map2020&window=person:demo/0');
      expect(client.requests, contains('person'));
      expect(find.text('Ada'), findsOneWidget);
      expect(find.text('Toute la carrière'), findsOneWidget);
      expect(history.last, '$map2020&window=person:demo/0');
      expect(find.text('Son parcours'), findsNothing);
      // A leader who is known for more than politics.
      client.overrides['person'] = {...fixture('person'), 'biography': 'P1'};
      await open(tester, map2020);
      await open(tester, '$map2020&window=person:demo/0');
      expect(find.text('Toute la carrière'), findsOneWidget);
      expect(find.text('Son parcours'), findsOneWidget);
      client.missing.add('person');
      await open(tester, map2020);
      await open(tester, '$map2020&window=person:demo/nobody');
      expect(
        find.text('Aucune source ne nomme cette personne.'),
        findsOneWidget,
      );
      await open(tester, map2020);
      // Nobody in politics, but someone with a life to tell.
      await open(tester, '$map2020&window=person:wikidata/P1');
      expect(client.requests.last, 'biography');
      expect(find.text('Ada Exemple'), findsOneWidget);
      expect(find.text('Son parcours'), findsOneWidget);
      await open(tester, map2020);

      for (final wrong in [
        'ballot:',
        'text:an',
        'person:demo/',
        'other:1',
        'ballot',
      ]) {
        await open(tester, '$map2020&window=$wrong');
        expect(history.last, map2020);
      }
    });

    testWidgets('goes back from a window without leaving the page', (
      tester,
    ) async {
      await start(tester);
      await openFrance(tester);
      await tester.tap(find.text('Apparence'));
      await tester.pumpAndSettle();
      await goBack(tester);
      expect(find.byType(ThemeSettingsView), findsNothing);
      expect(world.openId, france);
      expect(history, [map2020, '$map2020&place=$france']);
    });

    testWidgets('keeps what is looked for, and gives it back', (tester) async {
      client.overrides['search'] = found;
      await start(tester);
      await tester.tap(find.text('Rechercher'));
      await tester.pumpAndSettle();
      expect(address(), '$map2020&window=search:');
      for (final text in ['f', 'fr', 'fra']) {
        await tester.enterText(searched, text);
        await tester.pump(const Duration(milliseconds: 50));
      }
      await tester.pumpAndSettle();
      // A text that is typed is a single step.
      expect(history, [map2020, '$map2020&window=search:fra']);
      expect(client.requests.where((one) => one.startsWith('search')), [
        'search 2020-01-01 fra',
      ]);

      await tester.tap(find.widgetWithText(ListRow, 'France').last);
      await tester.pumpAndSettle();
      expect(world.openId, france);
      expect(history.length, 3);
      expect(address(), '$map2020&place=$france');

      await goBack(tester);
      expect(world.openId, isNull);
      expect(find.widgetWithText(TextField, 'fra'), findsOneWidget);
      await goBack(tester);
      expect(searched, findsNothing);
      expect(history, [map2020]);
    });

    testWidgets('opens a search, and what was found above it', (tester) async {
      client.overrides['search'] = found;
      await start(tester, view: '/race?window=search:dur');
      expect(find.widgetWithText(TextField, 'dur'), findsOneWidget);
      expect(client.requests, contains(startsWith('search')));
      expect(history.length, 1);

      await tester.tap(find.widgetWithText(ListRow, 'Durand Alimentation'));
      await tester.pumpAndSettle();
      expect(address(), endsWith('&window=company:company-1'));
      expect(find.text('Identifiants'), findsOneWidget);
      await goBack(tester);
      expect(find.text('Identifiants'), findsNothing);
      expect(address(), endsWith('&window=search:dur'));

      await open(tester, '$map2020&window=search:other');
      expect(find.widgetWithText(TextField, 'other'), findsOneWidget);
      expect(client.requests.last, endsWith(' other'));

      await open(tester, '$map2020&window=creation:C4');
      expect(find.text('Carnet sans date'), findsOneWidget);
      expect(history.last, '$map2020&window=creation:C4');

      await open(tester, '$map2020&window=institution:1');
      expect(searched, findsNothing);
      expect(find.text('Lieu de pouvoir'), findsOneWidget);
    });

    testWidgets('says nothing of what nobody knows', (tester) async {
      await start(
        tester,
        view:
            '/map?day=2020-01-01&borders=gone&color=indicator:gone'
            '&layers=gone,companies&subject=gone&line=gone&new=1',
      );
      expect(history, ['$map2020&layers=companies']);
      await open(tester, 'sign_in=token');
      expect(tester.takeException(), isNull);
    });

    testWidgets('waits for the choice of a perspective', (tester) async {
      final perspectives = fixture('perspectives');
      (perspectives['rows']! as List<Object?>).add({
        'key': 'other',
        'name': 'Autre',
        'description': '',
        'by_parent': false,
      });
      client.overrides['perspectives'] = perspectives;
      await start(tester, view: '/map?day=2020-01-01&place=$france');
      await tester.tap(find.text('Autre'));
      await tester.pumpAndSettle();
      expect(world.openId, france);
      expect(history, ['$map2020&place=$france'.replaceFirst('demo', 'other')]);
    });

    testWidgets('is copied by a button', (tester) async {
      String? copied;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        (call) async {
          if (call.method == 'Clipboard.setData') {
            copied =
                (call.arguments as Map<Object?, Object?>)['text'] as String?;
          }
          return null;
        },
      );
      await start(tester);
      await openFrance(tester);
      await tester.tap(find.text('Copier le lien'));
      await tester.pump();
      expect(find.text('Lien copié'), findsOneWidget);
      expect(copied, 'https://world.example/#$map2020&place=$france');
      await tester.pump(const Duration(seconds: 4));
      expect(find.text('Copier le lien'), findsOneWidget);
    });
  });

  testWidgets('a territory opens on what it is divided into', (tester) async {
    final map = fixture('map-2020');
    final germany = (map['features']! as List<Object?>).last! as Json;
    final properties = germany['properties']! as Json
      ..['divisions'] = [
        {'perspective': 'laender', 'name': 'Länder', 'territories': 16},
      ];
    final id = properties['territory_id']! as String;
    client.overrides['map-2020'] = map;
    client.closed.add(id);
    await start(tester);
    // It has no profile, but there is something to see.
    await tester.tap(find.widgetWithText(ListRow, 'Allemagne'));
    await tester.pumpAndSettle();
    expect(world.openId, id);
    expect(find.text('16'), findsOneWidget);
    expect(find.text('Pas de fiche à cette date'), findsNothing);

    client.overrides['map-2020'] = {
      ...fixture('map-1980'),
      'context': {...map['context']! as Json, 'within': id},
    };
    await tester.tap(find.widgetWithText(ListRow, 'Länder'));
    await tester.pumpAndSettle();
    expect(client.requests.last, 'map 2020-01-01 population $id');
    expect(world.openId, isNull);
    expect(find.text('Allemagne au 1er janvier 2020'), findsOneWidget);
    expect(find.textContaining('Est'), findsWidgets);

    // The day changes inside it too.
    world.goTo(DateTime.utc(1980));
    await tester.pumpAndSettle();
    expect(client.requests.last, 'map 1980-01-01 population $id');

    await tester.tap(find.bySemanticsLabel('Revenir à la carte précédente'));
    await tester.pumpAndSettle();
    expect(client.requests.last, 'map 1980-01-01 population');
    expect(find.text('Territoires au 1er janvier 1980'), findsOneWidget);
  });

  testWidgets('a profile refused after a change of date is explained', (
    tester,
  ) async {
    await start(tester);
    await openFrance(tester);
    world.goTo(DateTime.utc(1995));
    await tester.pumpAndSettle();
    expect(find.text('France'), findsOneWidget);
    expect(find.text('Pas de chiffre à cette date'), findsOneWidget);
    expect(find.textContaining(RegExp(r'\d personnes')), findsNothing);

    await tester.tap(find.bySemanticsLabel('Revenir à la liste'));
    await tester.pumpAndSettle();
    expect(find.text('Territoires au 1er janvier 1995'), findsOneWidget);
  });

  testWidgets('a late answer never replaces a newer one', (tester) async {
    await start(tester);
    final late = client.hold['1980-01-01'] = Completer<void>();
    world
      ..goTo(DateTime.utc(1980))
      ..goTo(DateTime.utc(2020));
    await tester.pumpAndSettle();
    late.complete();
    await tester.pumpAndSettle();
    expect(find.widgetWithText(ListRow, 'Allemagne'), findsOneWidget);
    expect(find.textContaining('Ouest'), findsNothing);
  });

  testWidgets('a missing value is explained, never shown as zero', (
    tester,
  ) async {
    final json = fixture('france-2020');
    final figure =
        (population(json)['figures']! as List<Object?>).first! as Json;
    figure
      ..['value'] = null
      ..['status'] = 'not_collected';
    client.overrides['france-2020'] = json;
    await start(tester);
    await openFrance(tester);
    expect(find.text('Non collecté'), findsOneWidget);
    expect(find.textContaining(RegExp(r'\d personnes')), findsOneWidget);
  });

  testWidgets('the reference comes first and says if it is official', (
    tester,
  ) async {
    await start(tester);
    await openFrance(tester);
    final reference = find.text('Référence · Source officielle');
    final other = find.text('Vérification · Organisme international');
    expect(
      tester.getTopLeft(reference).dy,
      lessThan(tester.getTopLeft(other).dy),
    );
    expect(find.textContaining('Aucun chiffre d’une source'), findsNothing);
  });

  testWidgets('a reference that is not official is never called so', (
    tester,
  ) async {
    final json = fixture('france-2020');
    final figures = population(json)['figures']! as List<Object?>;
    figures.removeAt(0);
    (figures.single! as Json)['role'] = 'reference';
    client.overrides['france-2020'] = json;
    await start(tester);
    await openFrance(tester);
    expect(find.text('Référence · Organisme international'), findsOneWidget);
    expect(find.textContaining('Aucun chiffre d’une source'), findsOneWidget);
  });

  testWidgets('figures older than the date are announced', (tester) async {
    final json = fixture('france-2020');
    (population(json)['figures']! as List<Object?>).removeAt(0);
    population(json)['last_day'] = '2020-12-31';
    client.overrides['france-2020'] = json;
    final map = fixture('map-2020');
    final feature = (map['features']! as List<Object?>).first! as Json;
    ((feature['properties']! as Json)['coverage']! as Json)
      ..['status'] = 'unavailable'
      ..['capabilities'] = <String>[]
      ..['last_day'] = '2020-12-31';
    (feature['properties']! as Json)['open_domains'] = ['government'];
    client.overrides['map-2020'] = map;
    await start(tester);
    expect(find.text('Chiffre plus ancien'), findsOneWidget);
    await openFrance(tester);
    expect(
      find.text(
        'Aucun chiffre à cette date. Le dernier connu est plus ancien : '
        'année 2020.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('the start is the day given by the API', (tester) async {
    client.overrides['timeline'] = {
      ...fixture('timeline'),
      'start_day': '1980-01-01',
    };
    await start(tester);
    expect(world.day, DateTime.utc(1980));
  });

  testWidgets('a source that is not a web page has no link', (tester) async {
    final json = fixture('france-2020');
    for (final figure in population(json)['figures']! as List<Object?>) {
      ((figure! as Json)['source']! as Json)['url'] = 'javascript:alert(1)';
    }
    client.overrides['france-2020'] = json;
    await start(tester);
    await openFrance(tester);
    expect(find.text('Source : Insee'), findsOneWidget);
    expect(find.text('Voir la source'), findsNothing);
  });

  testWidgets('a name in English is used and marked when French is missing', (
    tester,
  ) async {
    final json = fixture('map-2020');
    final feature = (json['features']! as List<Object?>).first! as Json;
    (feature['properties']! as Json)
      ..['names'] = <String>[]
      ..['other_names'] = [
        {'language': 'de', 'name': 'Frankreich'},
        {'language': 'en', 'name': 'French Republic'},
      ];
    client.overrides['map-2020'] = json;
    await start(tester);
    final row = find.widgetWithText(ListRow, 'French Republic');
    expect(row, findsOneWidget);
    expect(
      find.descendant(of: row, matching: find.text('Nom en anglais')),
      findsOneWidget,
    );
    expect(find.textContaining('Frankreich'), findsNothing);
    expect(find.textContaining('sans nom'), findsNothing);
  });

  testWidgets('the cursor follows the period of the borders', (tester) async {
    client.overrides['timeline'] = {
      'first_day': '0001-01-01',
      'last_day': '2024-12-31',
      'start_day': null,
      'figures': <Object?>[],
    };
    await start(tester);
    expect(world.day, DateTime.utc(2024, 12, 31));
    expect(world.shortcuts, [1, 500, 1000, 1500, 1800, 1900, 2024]);
    await tester.enterText(find.byType(TextField), '117');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.text('Territoires au 1er janvier 117'), findsOneWidget);
    expect(client.requests.last, 'map 0117-01-01 population');
  });

  testWidgets('projections open the future, and only them', (tester) async {
    await start(tester);
    expect(world.period!.last, world.today);
    client.overrides['timeline'] = {
      'first_day': '1949-05-23',
      'last_day': null,
      'start_day': null,
      'figures': [
        {'from': '2050-01-01', 'to': '2051-01-01'},
        {'from': '2100-01-01', 'to': '2101-01-01'},
      ],
    };
    world.choosePerspective(world.perspective!);
    await tester.pumpAndSettle();
    expect(world.day, DateTime.utc(2050));
    expect(world.period!.last, DateTime.utc(2100, 12, 31));
    expect(world.shortcuts, containsAll([2026, 2050, 2100]));
    expect(find.textContaining('dans le futur'), findsOneWidget);
    // Nobody knows who will govern, nor the works.
    client.overrides['france-2050'] = fixture('france-2020');
    client.requests.clear();
    world.open(world.map.value!.territories.first);
    await tester.pumpAndSettle();
    expect(client.requests.where((one) => one.startsWith('gov')), isEmpty);
    world.add(world.topicOf('public-works')!);
    final works = world.layerFor('public-works')! as WorksLayer;
    expect(works.controller.day, world.today);
    world.removeAll();

    // A measure stands for a year at most: it does not open the future.
    client.overrides['timeline'] = {
      'first_day': '1949-05-23',
      'last_day': null,
      'start_day': '2026-01-01',
      'figures': [
        {'from': '1980-01-01', 'to': '2027-01-01'},
      ],
    };
    world.choosePerspective(world.perspective!);
    await tester.pumpAndSettle();
    expect(world.day, world.today);
    expect(find.textContaining('dans le futur'), findsNothing);
  });

  testWidgets('without borders there is no cursor', (tester) async {
    client.overrides['timeline'] = {
      'first_day': null,
      'last_day': null,
      'start_day': null,
      'figures': <Object?>[],
    };
    await start(tester);
    expect(find.byType(TimeCursor), findsNothing);
    expect(world.day, DateTime.utc(2026, 12, 27));
  });

  testWidgets('the shortcuts lead to the figures', (tester) async {
    await start(tester);
    expect(world.shortcuts, [1980, 2020, 2026]);
    expect(world.day, DateTime.utc(2020));
  });

  testWidgets('the sources of the borders are credited on the map', (
    tester,
  ) async {
    final json = fixture('map-2020');
    (json['context']! as Json)['sources'] = [
      'Old Atlas 1.2, CC BY 4.0, https://example.org/atlas (repaired)',
    ];
    client.overrides['map-2020'] = json;
    await start(tester);
    expect(
      find.text(
        'Chiffres : Insee. Frontières : Old Atlas 1.2, CC BY 4.0 (repaired)',
      ),
      findsOneWidget,
    );
    await tester.tap(find.bySemanticsLabel('À propos de la carte'));
    await tester.pumpAndSettle();
    expect(find.textContaining('https://example.org/atlas'), findsOneWidget);
    // That of the figures too.
    expect(find.text('Voir la source'), findsNWidgets(2));
  });

  testWidgets('the user chooses between several perspectives', (tester) async {
    Json row(String name) => {
      'key': name,
      'name': name,
      'description': '',
      'by_parent': name == 'Inside',
    };
    client.overrides['perspectives'] = {
      'rows': [row('A'), row('B'), row('Inside')],
    };
    await start(tester);
    expect(client.requests, ['topics', 'freshness', 'queries', 'indicators']);
    await tester.tap(find.text('B'));
    await tester.pumpAndSettle();
    expect(client.requests, [
      'topics',
      'freshness',
      'queries',
      'indicators',
      'timeline  population',
      'map 2020-01-01 population',
    ]);
    expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
  });

  testWidgets('a failure can be retried', (tester) async {
    client.failure = const ApiUnreachable('test');
    await start(tester);
    expect(find.text('Le serveur ne répond pas.'), findsOneWidget);
    client.failure = null;
    await tester.tap(find.text('Réessayer'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
  });

  group('elections', () {
    Future<void> show(WidgetTester tester, {Size? size}) async {
      await start(tester, size: size ?? const Size(1280, 1400));
      await showTopic(tester, 'Élections');
    }

    Color? colourOf(WidgetTester tester, String name) => tester
        .widget<GeoMap>(find.byType(GeoMap))
        .features
        .firstWhere((one) => one.label == name)
        .color;

    testWidgets('are only asked when they are shown', (tester) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('election'))));
      await showTopic(tester, 'Élections');
      // The last one before the day of the map.
      expect(find.text('Référendum de 2018'), findsWidgets);
    });

    testWidgets('the one that is chosen moves the day and colours the map', (
      tester,
    ) async {
      await show(tester);
      client.requests.clear();
      await tester.tap(
        find.widgetWithText(
          ListRow,
          'Élection présidentielle de 2020, 2e tour',
        ),
      );
      await tester.pumpAndSettle();
      expect(world.day, DateTime.utc(2020, 4, 19));
      expect(client.requests, contains('election-map 2020-04-19'));
      expect(colourOf(tester, 'France'), const Color(0xFF1F6FB2));
      expect(
        colourOf(tester, 'Allemagne'),
        MapStyle.of(tester.element(find.byType(GeoMap))).land,
      );
      expect(find.text('50,13\u00A0%'), findsOneWidget);
      expect(find.text('Parti bleu · 401 voix'), findsOneWidget);
      expect(find.text('85,00\u00A0%'), findsOneWidget);
      expect(find.text('Camille Exemple (1)'), findsOneWidget);
      expect(find.text('Source : Nobody'), findsOneWidget);
      expect(find.textContaining('Résultats : Nobody'), findsOneWidget);
    });

    testWidgets('a territory without result says so', (tester) async {
      await show(tester);
      client.missing.add('election-result');
      world.open(
        world.map.value!.territories.firstWhere(
          (one) => formatNames(one.names) == 'Allemagne',
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.text('Aucun résultat connu ici pour cette élection.'),
        findsOneWidget,
      );
    });

    testWidgets('are in the profile, and lead to the map', (tester) async {
      await start(tester, size: const Size(1280, 2400));
      await openFrance(tester);
      final row = find.widgetWithText(
        ListRow,
        'Élection présidentielle de 2020, 1er tour',
      );
      expect(
        find.textContaining('Dominique Modèle en tête avec 46,67\u00A0%'),
        findsOneWidget,
      );
      await tester.ensureVisible(row);
      await tester.tap(row);
      await tester.pumpAndSettle();
      expect(world.elections.shown, isTrue);
      expect(world.elections.election?.code, 'sample-1');
      expect(world.day, DateTime.utc(2020, 4, 5));
    });

    testWidgets('those of a part of a country wait until it is open', (
      tester,
    ) async {
      final json = fixture('elections');
      final all = json['elections']! as List<Object?>;
      all.insert(0, {
        ...all.last! as Json,
        'code': 'regional',
        'kind': 'regional',
        'name': 'Élections régionales',
        'held_on': '2019-05-05',
        'territory_id': 'part',
      });
      client.overrides['elections'] = json;
      await show(tester);
      // The later one is not that of the map: it has no result in the other territories.
      expect(world.elections.election?.code, 'sample-referendum');
      expect(find.text('Élections régionales'), findsNothing);
      world.elections.openPlace('part');
      await tester.pumpAndSettle();
      expect(world.elections.listed.first.code, 'regional');
    });

    testWidgets('those of the other countries leave once one is open', (
      tester,
    ) async {
      final json = fixture('elections');
      final all = json['elections']! as List<Object?>;
      all.insert(0, {
        ...all.last! as Json,
        'code': 'abroad',
        'kind': 'parliament',
        'name': 'Élections du voisin',
        'held_on': '2019-05-05',
        'territory_id': 'abroad',
      });
      client.overrides['elections'] = json;
      await show(tester);
      expect(find.text('Élections du voisin'), findsOneWidget);
      final country = world.elections.election!.territoryId;
      // The one of the country that is open is shown, even if another is more recent.
      world.elections.openPlace('abroad');
      await tester.pumpAndSettle();
      expect(world.elections.election?.code, 'abroad');
      world.elections.openPlace(country);
      await tester.pumpAndSettle();
      expect(world.elections.election?.territoryId, country);
      expect(find.text('Élections du voisin'), findsNothing);
      expect(world.elections.listed, isNotEmpty);
    });

    testWidgets('several votes for each voter are not a share of them', (
      tester,
    ) async {
      final json = fixture('election-result');
      json['voters'] = 500;
      json['expressed'] = 800;
      client.overrides['election-result'] = json;
      await show(tester);
      expect(find.text('Voix'), findsOneWidget);
      expect(find.text('Exprimés'), findsNothing);
      expect(find.text('Blancs et nuls'), findsNothing);
      expect(find.text('160,00\u00A0%'), findsNothing);
    });

    testWidgets('colour the map under the marks, in place of another colour', (
      tester,
    ) async {
      await show(tester);
      world.add(world.topicOf('public-works')!);
      await tester.pumpAndSettle();
      expect(world.elections.shown, isTrue);
      expect(find.textContaining('Résultats : Nobody'), findsOneWidget);
      expect(find.textContaining('nombre de projets'), findsOneWidget);
      world.add(world.topicOf('indicator:population')!);
      await tester.pumpAndSettle();
      expect(world.elections.shown, isFalse);
      expect(world.layers, hasLength(1));
    });

    testWidgets('the referendums can be looked at alone', (tester) async {
      await start(tester);
      await showTopic(tester, 'Référendums');
      expect(find.text('Référendum de 2018'), findsWidgets);
      expect(
        world.elections.listed.every((one) => one.kind == 'referendum'),
        isTrue,
      );
    });

    testWidgets('fit a phone', (tester) async {
      await show(tester, size: const Size(390, 844));
      expect(world.elections.shown, isTrue);
      expect(tester.takeException(), isNull);
    });
  });

  group('public works', () {
    Future<void> show(WidgetTester tester, {Size? size}) async {
      await start(tester, size: size ?? const Size(1280, 900));
      await showTopic(tester, 'Travaux publics');
    }

    Future<void> openTown(WidgetTester tester) async {
      await tester.tap(find.widgetWithText(ListRow, 'Ville-Exemple'));
      await tester.pumpAndSettle();
    }

    testWidgets('are only asked when they are shown', (tester) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('works'))));
      await showTopic(tester, 'Travaux publics');
      expect(client.requests.last, 'works 2020-01-01');
      expect(find.text('4 projets dans 2 lieux'), findsOneWidget);
      expect(find.textContaining('1 projet n’a pas de lieu'), findsOneWidget);
      expect(find.textContaining('Pas de repère sur la carte'), findsOneWidget);
      expect(
        find.textContaining('Travaux publics : Sample points'),
        findsOneWidget,
      );

      await removeTopic(tester, 'Travaux publics');
      expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
      expect(find.textContaining('Sample points'), findsNothing);
    });

    testWidgets('a mark opens its place, with exact costs and the source', (
      tester,
    ) async {
      await show(tester);
      await tester.tap(find.bySemanticsLabel('Ville-Exemple, 2'));
      await tester.pumpAndSettle();
      expect(find.text('271\u00A0336,50\u00A0€ HT'), findsOneWidget);
      expect(find.text('90\u00A0000\u00A0€ HT'), findsOneWidget);
      expect(
        find.text('Entreprise : Travaux Exemple (SIREN 000000000)'),
        findsOneWidget,
      );
      expect(find.text('Source : Nobody'), findsOneWidget);
      expect(find.text('Made up.'), findsOneWidget);
    });

    testWidgets('a missing cost is said, never shown as zero', (tester) async {
      final json = fixture('works-town-2020');
      final work = (json['works']! as List<Object?>).first! as Json;
      (work['amounts']! as List<Object?>).removeAt(0);
      client.overrides['works-town-2020'] = json;
      await show(tester);
      await openTown(tester);
      expect(find.text('Coût non communiqué'), findsOneWidget);
      expect(find.text('52\u00A0567\u00A0€ HT'), findsOneWidget);
    });

    testWidgets('many works are shown little by little', (tester) async {
      final json = fixture('works-town-2020');
      final work = (json['works']! as List<Object?>).first! as Json;
      json['works'] = [
        for (var id = 0; id < 150; id++) {...work, 'id': id, 'title': 'N° $id'},
      ];
      client.overrides['works-town-2020'] = json;
      await show(tester);
      await openTown(tester);
      expect(find.text('N° 99'), findsOneWidget);
      expect(find.text('N° 100'), findsNothing);
      await tester.ensureVisible(find.text('Afficher la suite'));
      await tester.tap(find.text('Afficher la suite'));
      await tester.pumpAndSettle();
      expect(find.text('N° 149'), findsOneWidget);
      expect(find.text('Afficher la suite'), findsNothing);
    });

    testWidgets('the search is kept for the works of a place', (tester) async {
      await show(tester);
      await tester.tap(find.text('Ronds-points'));
      await tester.pumpAndSettle();
      expect(
        client.requests.last,
        'works 2020-01-01 ${workSearches[WorkNature.works]!.first.search}',
      );
      await openTown(tester);
      expect(
        client.requests.last,
        'works-town 2020-01-01 ${workSearches[WorkNature.works]!.first.search}',
      );
      await tester.tap(find.bySemanticsLabel('Revenir à la liste'));
      await tester.pumpAndSettle();
      final works = world.layerFor('public-works')! as WorksLayer;
      expect(
        works.controller.search,
        workSearches[WorkNature.works]!.first.search,
      );
      expect(
        find.text(workSearches[WorkNature.works]!.first.search),
        findsOneWidget,
      );
    });

    testWidgets('the grants have their own words', (tester) async {
      final json = fixture('works-town-2020');
      final work = (json['works']! as List<Object?>).first! as Json;
      json['works'] = [
        {
          ...work,
          'title': 'Club : sport',
          'amounts': [(work['amounts']! as List<Object?>).last],
        },
      ];
      json['total'] = 10216;
      client.overrides['works-town-2020'] = json;
      await show(tester);
      await tester.tap(find.text('Ronds-points'));
      await tester.pumpAndSettle();
      await showTopic(tester, 'Subventions');
      // What was searched for in the works is forgotten.
      expect(client.requests.last, 'works 2020-01-01 grants');
      expect(find.text('Ronds-points'), findsNothing);
      expect(find.text('4 versements dans 2 lieux'), findsOneWidget);
      await openTown(tester);
      expect(client.requests.last, 'works-town 2020-01-01 grants');
      expect(
        find.text('Association : Travaux Exemple (SIREN 000000000)'),
        findsOneWidget,
      );
      // A grant is not a part of a cost that would be missing.
      expect(find.text('Coût non communiqué'), findsNothing);
      expect(find.textContaining('les plus élevés sur 10'), findsOneWidget);
    });

    testWidgets('a day without works leads to those of the source', (
      tester,
    ) async {
      client.overrides['works-2020'] = {
        ...fixture('works-2020'),
        'places': <Object?>[],
        'works_without_place': 0,
      };
      await start(tester);
      world.goTo(DateTime.utc(2026));
      await showTopic(tester, 'Travaux publics');
      expect(find.text('Aucun travail à cette date.'), findsOneWidget);
      await tester.tap(find.text('Aller en 2021'));
      await tester.pumpAndSettle();
      expect(world.day, DateTime.utc(2021, 12, 31));
      expect(client.requests, contains('works 2021-12-31'));
    });

    testWidgets('many places are cut, and found by their name', (tester) async {
      final json = fixture('works-2020');
      final places = json['places']! as List<Object?>;
      final town = places.first! as Json;
      for (var id = 3; id < 203; id++) {
        places.add({...town, 'id': id, 'name': 'Village $id', 'works': 1});
      }
      client.overrides['works-2020'] = json;
      await show(tester);
      expect(find.byType(ListRow), findsNWidgets(100));
      expect(find.textContaining('100 lieux affichés sur 202'), findsOneWidget);
      await tester.enterText(
        find.widgetWithText(TextField, 'Trouver un lieu'),
        'village 202',
      );
      await tester.pumpAndSettle();
      expect(find.widgetWithText(ListRow, 'Village 202'), findsOneWidget);
      expect(find.byType(ListRow), findsOneWidget);
    });

    testWidgets('a failure can be retried', (tester) async {
      await start(tester);
      client.failure = const ApiUnreachable('test');
      await showTopic(tester, 'Travaux publics');
      expect(find.text('Le serveur ne répond pas.'), findsOneWidget);
      client.failure = null;
      await tester.tap(find.text('Réessayer'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(ListRow, 'Ville-Exemple'), findsOneWidget);
    });
  });

  group('infrastructures', () {
    testWidgets('fit a phone', (tester) async {
      await start(tester, size: const Size(390, 844));
      await showTopic(tester, 'Centrales électriques');
      expect(find.text('Centrales électriques : 3'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    Future<void> show(WidgetTester tester) async {
      await start(tester);
      await showTopic(tester, 'Centrales électriques');
    }

    GeoMap map(WidgetTester tester) => tester.widget(find.byType(GeoMap));

    testWidgets('a kind is on the map, with its source', (tester) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('infra'))));
      await showTopic(tester, 'Grandes sociétés');
      await showTopic(tester, 'Centrales électriques');
      expect(client.requests.last, 'infrastructures 2020-01-01 power-plants');
      expect(world.layerFor('companies'), isNull);
      expect(map(tester).marks, hasLength(3));
      expect(find.text('Centrales électriques : 3'), findsOneWidget);
      expect(find.text('120\u00A0MW'), findsOneWidget);
      expect(find.text("Source : Archives d'exemple"), findsOneWidget);
      expect(find.text('Infrastructures inventées.'), findsOneWidget);

      await tester.tap(find.widgetWithText(ListRow, 'Centrale du Fleuve'));
      await tester.pumpAndSettle();
      expect(find.text('Propriétaire : Énergie Exemple'), findsOneWidget);
      expect(
        find.text('Dates : début : 1er mars 1978, fin inconnue'),
        findsOneWidget,
      );
      expect(find.text('Existence incertaine à cette date'), findsOneWidget);
      await tester.tap(find.bySemanticsLabel('Revenir à la liste'));
      await tester.pumpAndSettle();

      await removeTopic(tester, 'Centrales électriques');
      expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
      expect(map(tester).marks, isEmpty);
    });

    testWidgets('a station has its passengers and the trains that leave it', (
      tester,
    ) async {
      await show(tester);
      await tester.tap(find.widgetWithText(ListRow, 'Centrale du Fleuve'));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'infrastructure-figures 2020-01-01');
      expect(
        find.text('47\u00A0278\u00A0206\u00A0voyageurs, année 2025'),
        findsOneWidget,
      );
      expect(
        find.byTooltip('2024 : 42\u00A0434\u00A0779\u00A0voyageurs'),
        findsOneWidget,
      );
      expect(
        find.text(
          'La façon de compter change en 2025 : ne comparez pas avec les années d’avant.',
        ),
        findsOneWidget,
      );
      // Its two ways to count are not compared.
      expect(find.textContaining('Année la plus forte'), findsNothing);
      expect(find.text('Ponctualité des TGV'), findsOneWidget);
      expect(find.byType(ShareBar), findsNWidgets(3));
      expect(find.text('Licence : ODbL 1.0'), findsWidgets);

      client.missing.add('infrastructure-figures');
      world.goTo(DateTime.utc(1995));
      await tester.pumpAndSettle();
      expect(find.text('Ponctualité des TGV'), findsNothing);
    });

    testWidgets('one category can be shown alone', (tester) async {
      await show(tester);
      await tester.tap(find.text('Tout'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(MenuItemButton, 'Nucléaire'));
      await tester.pumpAndSettle();
      expect(map(tester).marks.single.label, 'Centrale du Fleuve');
      expect(find.text('Centrales électriques : 1'), findsOneWidget);
      await tester.tap(find.byTooltip('Supprimer'));
      await tester.pumpAndSettle();
      expect(map(tester).marks, hasLength(3));
    });

    testWidgets('roads are lines, with a legend', (tester) async {
      final answer = fixture('infrastructures-lines');
      final major = (answer['lines']! as List<Object?>).single! as Json;
      client.overrides['infrastructures-lines'] = {
        ...answer,
        'lines': [
          major,
          {...major, 'category': 'secondary', 'certainly_valid': true},
        ],
      };
      await start(tester);
      await showTopic(tester, 'Routes');
      expect(client.requests.last, 'infrastructures 2020-01-01 roads');
      expect(map(tester).marks, isEmpty);
      // The major ones are the last, above the others.
      final [below, above] = map(tester).lines;
      expect(above.width, greaterThan(below.width));
      expect((above.uncertain, below.uncertain), (true, false));
      expect(find.text('Grand axe'), findsOneWidget);
      expect(find.textContaining('En pointillés'), findsOneWidget);
    });

    testWidgets('a territory of the map keeps only its own', (tester) async {
      await show(tester);
      final germany = world.map.value!.territories.last;
      map(tester).onSelected(germany.id);
      await tester.pumpAndSettle();
      expect(
        client.requests.last,
        'infrastructures 2020-01-01 power-plants ${germany.id}',
      );
      await tester.tap(find.text('Allemagne : revenir au monde'));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'infrastructures 2020-01-01 power-plants');
    });

    testWidgets('a day before the source leads to its first day', (
      tester,
    ) async {
      final answer = fixture('infrastructures-points');
      final source = (answer['sources']! as List<Object?>).single! as Json;
      source['first_day'] = '2022-05-13';
      client.overrides['infrastructures-points'] = {
        ...answer,
        'total': 0,
        'points': <Object?>[],
      };
      await show(tester);
      expect(find.text('Rien de connu ici à cette date.'), findsOneWidget);
      await tester.tap(find.text('Aller au 13 mai 2022'));
      await tester.pumpAndSettle();
      expect(world.day, DateTime.utc(2022, 5, 13));
      expect(
        client.requests,
        contains('infrastructures 2022-05-13 power-plants'),
      );
    });

    testWidgets('a list that was cut is announced', (tester) async {
      client.overrides['infrastructures-points'] = {
        ...fixture('infrastructures-points'),
        'total': 34936,
      };
      await show(tester);
      expect(find.text('Centrales électriques : 34\u00A0936'), findsOneWidget);
      expect(find.textContaining('Seuls les 3 éléments'), findsOneWidget);
    });

    testWidgets('a failure can be retried', (tester) async {
      await start(tester);
      client.failure = const ApiUnreachable('test');
      await showTopic(tester, 'Centrales électriques');
      expect(find.text('Le serveur ne répond pas.'), findsOneWidget);
      client.failure = null;
      await tester.tap(find.text('Réessayer'));
      await tester.pumpAndSettle();
      expect(map(tester).marks, hasLength(3));
    });
  });

  group('companies', () {
    Future<void> show(WidgetTester tester) async {
      await start(tester);
      await showTopic(tester, 'Grandes sociétés');
    }

    testWidgets('are listed with their number and their sources', (
      tester,
    ) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('compan'))));
      await showTopic(tester, 'Travaux publics');
      await showTopic(tester, 'Grandes sociétés');
      expect(client.requests.last, 'companies 2020-01-01');
      expect(find.text('2 sociétés connues'), findsOneWidget);
      expect(find.textContaining('zone vide'), findsOneWidget);
      expect(
        find.textContaining('Grandes sociétés : Invented'),
        findsOneWidget,
      );
      expect(find.text('Source : Demonstration'), findsOneWidget);

      await removeTopic(tester, 'Grandes sociétés');
      expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
    });

    testWidgets('one opens with its history', (tester) async {
      await show(tester);
      await tester.tap(find.widgetWithText(ListRow, 'Moulins Durand'));
      await tester.pumpAndSettle();
      expect(
        find.text('Création : 1er mars 1962, toujours en activité'),
        findsOneWidget,
      );
      for (final text in [
        'Lyon (FR)',
        'Dijon (FR)',
        'Durand Alimentation',
        'Meunerie',
        '250 à 499 salariés',
        'SIREN (France) : 000000001',
      ]) {
        expect(find.text(text), findsOneWidget, reason: text);
      }
      expect(
        find.text('début : 1er mars 1962, fin : 31 août 2004 · Demonstration'),
        findsOneWidget,
      );
      expect(find.text('en 2020 · Demonstration'), findsOneWidget);
      expect(find.text('Source : Demonstration'), findsOneWidget);

      // Its history does not depend on the day: it stays open.
      final asked = client.requests.where((r) => r.startsWith('company'));
      expect(asked, hasLength(1));
      world.goTo(DateTime.utc(1980));
      await tester.pumpAndSettle();
      expect(asked, hasLength(1));
      expect(find.text('Meunerie'), findsOneWidget);
      await tester.tap(find.bySemanticsLabel('Revenir à la liste'));
      await tester.pumpAndSettle();
      expect(find.text('Sociétés au 1er janvier 1980'), findsOneWidget);
    });

    testWidgets('a territory of the map keeps only its own', (tester) async {
      await show(tester);
      // One that has no profile can be chosen too.
      final germany = world.map.value!.territories.last;
      final map = tester.widget<GeoMap>(find.byType(GeoMap));
      expect(map.features.every((feature) => feature.enabled), isTrue);
      map.onSelected(germany.id);
      await tester.pumpAndSettle();
      expect(client.requests.last, 'companies 2020-01-01 ${germany.id}');
      expect(world.openId, isNull);
      await tester.tap(find.text('Allemagne : revenir au monde'));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'companies 2020-01-01');
    });

    testWidgets('the seats of power have their own list', (tester) async {
      await show(tester);
      await showTopic(tester, 'Lieux de pouvoir');
      expect(client.requests.last, 'institutions 2020-01-01');
      expect(find.text('2 sociétés connues'), findsNothing);
      expect(find.text('1 lieu connu'), findsOneWidget);
      expect(
        find.text('Ancien palais · parlement · date non confirmée'),
        findsOneWidget,
      );
    });

    testWidgets('a list that was cut is announced', (tester) async {
      client.overrides['companies-1980'] = {
        ...fixture('companies-1980'),
        'total': 12000,
      };
      await show(tester);
      expect(find.text('12\u00A0000 sociétés connues'), findsOneWidget);
      expect(find.textContaining('Seules les 2 plus grandes'), findsOneWidget);
    });

    testWidgets('a failure can be retried', (tester) async {
      await start(tester);
      client.failure = const ApiUnreachable('test');
      await showTopic(tester, 'Grandes sociétés');
      client.failure = null;
      await tester.tap(find.text('Réessayer'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(ListRow, 'Muster Werke'), findsOneWidget);
    });
  });

  group('the heritage', () {
    Future<void> show(WidgetTester tester) async {
      await start(tester);
      await showTopic(tester, 'Patrimoine mondial');
    }

    testWidgets('is only asked when it is shown, kind by kind', (tester) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('heritage'))));
      await showTopic(tester, 'Patrimoine mondial');
      expect(client.requests.last, 'heritage 2020-01-01 world-heritage');
      expect(find.text('2 sites connus'), findsOneWidget);
      expect(find.textContaining('pas de repère sur la carte'), findsOneWidget);
      expect(
        find.textContaining('Patrimoine mondial : Inventaire'),
        findsOneWidget,
      );

      await showTopic(tester, 'Monuments');
      expect(client.requests.last, 'heritage 2020-01-01 monument');
    });

    testWidgets('a mark opens its site, with its dates in words', (
      tester,
    ) async {
      await show(tester);
      await tester.tap(find.bySemanticsLabel("Vieille ville d'Exemple, 1"));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'site 2020-01-01');
      expect(
        find.text('Construction ou origine : XIIe siècle'),
        findsOneWidget,
      );
      expect(find.text('Monument historique, depuis 1862'), findsOneWidget);
      expect(find.textContaining('Il existait déjà avant'), findsNothing);
      expect(find.text('Source : Musée d\'exemple'), findsOneWidget);
    });

    testWidgets('a site leads to its company, and back to the map', (
      tester,
    ) async {
      Json linked(String name, String kind, String key, Json? page) {
        final group = (fixture('members')['groups']! as List).first as Json;
        final link = (group['links']! as List).first as Json;
        return {
          ...fixture('members'),
          'groups': [
            {
              ...group,
              'name': name,
              'links': [
                {
                  ...link,
                  'partner': {
                    'kind': kind,
                    'key': key,
                    'name': '$kind $key',
                    'page': page,
                  },
                },
              ],
            },
          ],
        };
      }

      final site =
          (fixture('heritage')['sites']! as List).last as Json; // Not open yet.
      client.overrides['site'] = {...fixture('site'), 'links_key': 'Q7'};
      client.overrides['links monument'] = linked(
        'Géré par',
        'organization',
        'Q0',
        {'topic': 'companies', 'id': 'c'},
      );
      final company = fixture('company');
      client.overrides['company'] = {
        ...company,
        'facts': [
          ...company['facts']! as List<Object?>,
          {
            ...(company['facts']! as List).first as Json,
            'kind': 'code',
            'scheme': 'wikidata',
            'value': 'Q0',
          },
        ],
      };
      client.overrides['members'] = linked(
        'Gère ces monuments',
        'monument',
        'Q7',
        {'topic': 'heritage:world-heritage', 'id': '${site['id']}'},
      );
      await show(tester);
      await tester.tap(find.bySemanticsLabel("Vieille ville d'Exemple, 1"));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'links monument 2020-01-01');
      expect(find.text('Géré par'), findsOneWidget);

      Future<void> tap(Finder finder) async {
        await tester.ensureVisible(finder);
        await tester.pumpAndSettle();
        await tester.tap(finder);
        await tester.pumpAndSettle();
      }

      await tap(find.widgetWithText(ListRow, 'Organization Q0'));
      expect(client.requests, contains('company'));
      expect(client.requests.last, 'links organization 2020-01-01');
      await tap(find.widgetWithText(ListRow, 'Monument Q7'));
      await tap(find.text('Voir sur la carte'));
      expect(find.byType(Dialog), findsNothing);
      expect(world.focus!.openId, '${site['id']}');
      expect(world.day, DateTime.utc(2020));
    });

    testWidgets('a protection is never taken for a construction', (
      tester,
    ) async {
      client.overrides['site'] = {
        ...fixture('site'),
        'starts_when': 'listed',
        'built': '',
      };
      await show(tester);
      await tester.tap(find.widgetWithText(ListRow, 'Vallée retirée'));
      await tester.pumpAndSettle();
      expect(
        find.text('Date de construction ou d’origine inconnue'),
        findsOneWidget,
      );
      expect(find.textContaining('Il existait déjà avant'), findsOneWidget);
    });

    testWidgets('a day before the list leads to its start', (tester) async {
      client.overrides['heritage'] = {
        ...fixture('heritage'),
        'sites': <Object?>[],
        'kinds': [
          for (final kind in fixture('heritage')['kinds']! as List<Object?>)
            {...kind! as Json, 'first_day': '2020-06-01'},
        ],
      };
      await show(tester);
      expect(find.text('Aucun site connu à cette date.'), findsOneWidget);
      expect(find.text('Aller en 2021'), findsOneWidget);
    });
  });

  group('the known people', () {
    Future<void> show(WidgetTester tester) async {
      await start(tester);
      await showTopic(tester, 'Arts');
    }

    testWidgets('are asked by domain, place and time', (tester) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('biographies'))));
      await showTopic(tester, 'Arts');
      expect(client.requests.last, 'biographies 2020-01-01 arts life day');
      expect(find.text('2 personnes connues'), findsOneWidget);
      expect(find.textContaining('1900 – 1985'), findsOneWidget);
      expect(find.textContaining('Le lieu ne dit pas'), findsOneWidget);
      expect(find.text("Source : Académie d'exemple"), findsOneWidget);

      await tester.tap(find.text('En vie à cette date'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('De toutes les époques').last);
      await tester.pumpAndSettle();
      expect(client.requests.last, 'biographies 2020-01-01 arts life all');
    });

    testWidgets('a territory keeps only its own', (tester) async {
      await show(tester);
      final france = world.map.value!.territories.first;
      world.touch(france);
      await tester.pumpAndSettle();
      expect(
        client.requests.last,
        'biographies 2020-01-01 arts life day ${france.id}',
      );
    });

    testWidgets('a person opens with the steps of their life', (tester) async {
      await show(tester);
      final layer = world.layerFor('people:arts')!;
      expect(layer.marks, hasLength(2));
      await tester.tap(find.widgetWithText(ListRow, 'Ada Exemple'));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'biography');
      // What another source says of her, with its name.
      expect(find.text("Bibliothèque d'exemple"), findsWidgets);
      expect(find.text("Physicienne. Prix d'exemple"), findsOneWidget);
      expect(find.text('Son parcours'), findsOneWidget);
      expect(find.text('Naissance : Ville-Exemple'), findsOneWidget);
      expect(find.textContaining('début : 1930'), findsOneWidget);
      // Nobody knows when: it is apart.
      expect(find.text('Sans date connue'), findsOneWidget);
      expect(find.text('École sans date'), findsOneWidget);
      expect(find.text('10 décembre 1950'), findsOneWidget);
      // The map has the places of this life.
      expect(layer.marks.map((mark) => mark.label), [
        'Naissance : Ville-Exemple',
        'Travail : Ville-Exemple',
      ]);
      layer.open(layer.marks.first.id.split('/').last);
      await tester.pumpAndSettle();
      expect(find.text('Son parcours'), findsOneWidget);

      await tester.tap(find.bySemanticsLabel('Revenir à la liste'));
      await tester.pumpAndSettle();
      expect(layer.marks, hasLength(2));
    });
  });

  group('the known creations', () {
    testWidgets('are asked by domain and time, and open', (tester) async {
      await start(tester);
      await showTopic(tester, 'Œuvres');
      expect(client.requests.last, 'creations 2020-01-01 arts past');
      expect(find.text('3 résultats'), findsOneWidget);
      // Nobody says where the notebook is.
      final layer = world.layerFor('creations:arts')!;
      expect(layer.marks, hasLength(2));

      await tester.tap(find.text('Faites avant cette date'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Des dix dernières années').last);
      await tester.pumpAndSettle();
      expect(client.requests.last, 'creations 2020-01-01 arts decade');
      expect(layer.filter, 'decade');

      layer.open('C2');
      await tester.pumpAndSettle();
      expect(find.text('Mouvement : exemplisme'), findsOneWidget);
      expect(
        find.text('Conservé aujourd’hui à : Ville-Exemple'),
        findsOneWidget,
      );
      await tester.tap(find.widgetWithText(ListRow, 'Ada Exemple'));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'biography');
      expect(find.text('Son parcours'), findsOneWidget);
      expect(find.text('Ses découvertes et ses œuvres'), findsOneWidget);
    });
  });

  test('an invention has no number of deaths', () {
    final events = fixture('events');
    final plague = (events['events']! as List<Object?>).first! as Json;
    expect(WorldEvent.fromJson(plague).tellsDeaths, isTrue);
    final invention = {...plague, 'category': 'invention'};
    expect(WorldEvent.fromJson(invention).tellsDeaths, isFalse);
  });

  group('the events', () {
    Future<void> show(WidgetTester tester) async {
      await start(tester);
      await showTopic(tester, 'Épidémie');
    }

    testWidgets('are listed by category, and say what is not known', (
      tester,
    ) async {
      await start(tester);
      await showTopic(tester, 'Travaux publics');
      expect(client.requests, isNot(contains(startsWith('events'))));
      await showTopic(tester, 'Épidémie');
      expect(client.requests, contains('events 2020-01-01'));
      expect(find.textContaining('projets dans'), findsNothing);
      expect(find.text('2 événements connus'), findsOneWidget);
      expect(find.text('Épidémie, de 1979 à 1981'), findsOneWidget);
      expect(find.text('12\u00A0000 morts'), findsOneWidget);
      expect(find.text('Moins de 10\u00A0000 morts'), findsOneWidget);
      expect(find.text('D’après : Dupont, 1999'), findsOneWidget);
      expect(find.text("Source : Archives d'exemple"), findsOneWidget);
      expect(find.textContaining('le nombre de lieux touchés'), findsOneWidget);

      // The other categories come from the same answer.
      client.requests.clear();
      world.add(world.topicOf('event:treaty')!);
      world.reveal('event:treaty');
      await tester.pumpAndSettle();
      expect(client.requests, isEmpty);
      expect(find.text('1 événement connu'), findsOneWidget);
      // Nobody expects a number of deaths for a treaty.
      expect(find.text('Nombre de morts inconnu'), findsNothing);
      expect(find.textContaining('Sans lieu précis'), findsOneWidget);

      await removeTopic(tester, 'Traité');
      await removeTopic(tester, 'Épidémie');
      expect(world.events.shown, isFalse);
      expect(find.widgetWithText(ListRow, 'France'), findsOneWidget);
    });

    testWidgets('show where the fighting was', (tester) async {
      await start(tester);
      await showTopic(tester, 'Bataille');
      expect(client.requests, contains('conflict-zones 2020-01-01'));
      expect(find.text('1 zone de conflit'), findsOneWidget);
      expect(find.text('Guerre d\'Exemple'), findsOneWidget);
      expect(
        find.text('2 batailles connues, dont 1 ce jour-là'),
        findsOneWidget,
      );
      expect(find.textContaining('pas une ligne de front'), findsOneWidget);
      expect(
        find.text('Combats à cette date, au mois près depuis 1989'),
        findsOneWidget,
      );
      final areas = tester.widget<GeoMap>(find.byType(GeoMap)).areas;
      // The fights of the day are drawn over those of the months around.
      expect(areas, hasLength(2));
      expect(areas.last.color.a, greaterThan(areas.first.color.a));

      // Since 1989, the source counts the deaths of each month instead of naming battles.
      final json = fixture('conflict-zones');
      final zone = (json['zones']! as List<Object?>).single! as Json;
      client.overrides['conflict-zones'] = {
        ...json,
        'zones': [
          {...zone, 'fights': 0, 'ongoing_fights': 0, 'deaths': 3418},
        ],
      };
      world.goTo(DateTime.utc(1995, 6));
      await tester.pumpAndSettle();
      expect(find.text('environ 3\u00A0400 morts en un an'), findsOneWidget);

      // A date without any fight has neither areas nor a legend about them.
      client.overrides['conflict-zones'] = {
        ...fixture('conflict-zones'),
        'zones': <Object?>[],
      };
      world.goTo(DateTime.utc(1980, 6));
      await tester.pumpAndSettle();
      expect(tester.widget<GeoMap>(find.byType(GeoMap)).areas, isEmpty);
      expect(
        find.text('Combats à cette date, au mois près depuis 1989'),
        findsNothing,
      );
    });

    testWidgets('a mark keeps those of its place, until the day changes', (
      tester,
    ) async {
      await show(tester);
      final map = tester.widget<GeoMap>(find.byType(GeoMap));
      expect(map.marks.map((mark) => mark.label), [
        'Ville-Exemple',
        'Pays-Exemple',
        'Continent',
      ]);
      map.onMarkSelected!(map.marks.last.id);
      await tester.pumpAndSettle();
      expect(find.text('1 événement connu'), findsOneWidget);
      expect(find.text('Grippe'), findsOneWidget);
      await tester.tap(find.text('Continent : revenir au monde'));
      await tester.pumpAndSettle();
      expect(find.text('2 événements connus'), findsOneWidget);

      world.events.lookIn(world.events.events.value!.events.first.places.first);
      world.goTo(DateTime.utc(1980, 6));
      await tester.pumpAndSettle();
      expect(client.requests, contains('events 1980-06-01'));
      expect(find.text('2 événements connus'), findsOneWidget);
    });

    testWidgets('those of a territory lead to their time', (tester) async {
      final json = fixture('history');
      final plague = (json['events']! as List<Object?>).single! as Json;
      json['events'] = [
        for (var year = 1720; year < 1728; year++)
          {
            ...plague,
            'id': year,
            'title': 'Peste $year',
            'period': {
              ...plague['period']! as Json,
              'from': {
                'earliest': '$year-01-01',
                'latest': '$year-12-31',
                'precision': 'year',
              },
            },
          },
      ];
      client.overrides['history'] = json;
      client.overrides['france-1720'] = fixture('france-1980');
      client.overrides['government-1720'] = fixture('government-1980');
      await start(tester);
      await tester.tap(find.widgetWithText(ListRow, 'France'));
      await tester.pumpAndSettle();
      // The closest ones to the day first.
      expect(find.text('Peste 1727'), findsOneWidget);
      expect(find.text('Peste 1722'), findsNothing);
      await tester.ensureVisible(find.text('Afficher les 8'));
      await tester.tap(find.text('Afficher les 8'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Peste 1720'));
      await tester.tap(find.text('Peste 1720'));
      await tester.pumpAndSettle();
      expect(world.day, DateTime.utc(1720, 7));
      expect(world.events.shown, isTrue);
      expect(client.requests, contains('events 1720-07-01'));
    });

    testWidgets('earthquakes and volcanoes are listed apart', (tester) async {
      Json natural(int id, String kind, String title, {int? deaths}) => {
        'id': id,
        'category': kind,
        'category_name': kind == 'eruption' ? 'Éruption volcanique' : 'Séisme',
        'title': title,
        'location': 'JAPAN: HONSHU',
        'places': [
          {
            'id': id,
            'name': 'Lieu $id',
            'point': [142.4, 38.3],
          },
        ],
        'deaths': deaths,
        'deaths_below': null,
        'citation': 'NOAA',
        'note': '',
        'period': {
          'from': {
            'earliest': '2019-03-11',
            'latest': '2019-03-11',
            'precision': 'day',
          },
          'to': {
            'earliest': '2019-03-12',
            'latest': '2019-03-12',
            'precision': 'day',
          },
          // Neither goes on, on the day shown.
          'certainly_valid': false,
        },
        'source': 'sample-events',
      };

      final natures = [
        natural(100, 'eruption', 'Etna'),
        for (var id = 101; id < 110; id++)
          natural(id, 'earthquake', 'Séisme $id'),
        natural(110, 'earthquake', 'Japon, magnitude 9,1', deaths: 18423),
      ];
      final json = fixture('events');
      client.overrides['events'] = {
        ...json,
        'events': [...json['events']! as List<Object?>, ...natures],
      };
      client.overrides['history'] = {
        ...fixture('history'),
        'events': [
          ...fixture('history')['events']! as List<Object?>,
          ...natures,
        ],
      };
      await start(tester);
      await showTopic(tester, 'Éruption volcanique');
      expect(find.text('Volcans actifs : 1'), findsOneWidget);
      // Deaths that nobody counted are not announced.
      expect(find.text('Éruption volcanique, 11 mars 2019'), findsOneWidget);
      await showTopic(tester, 'Séisme');
      expect(find.text('Séismes depuis un an : 10'), findsOneWidget);
      expect(find.text('Et 2 autres sur la carte.'), findsOneWidget);
      expect(
        find.text('Séisme, 11 mars 2019 · 18\u00A0423 morts'),
        findsOneWidget,
      );

      final map = tester.widget<GeoMap>(find.byType(GeoMap));
      final mark = map.marks.singleWhere(
        (mark) => mark.id == 'event:earthquake/110',
      );
      expect(mark.label, 'Japon, magnitude 9,1');
      expect(mark.icon, AppIcons.earthquake);
      await tester.ensureVisible(find.text('Japon, magnitude 9,1'));
      await tester.tap(find.text('Japon, magnitude 9,1'));
      await tester.pumpAndSettle();
      expect(find.text('1 événement connu'), findsOneWidget);
      expect(find.text('Lieu : Lieu 110'), findsOneWidget);
      expect(find.text('Jours exacts inconnus'), findsNothing);

      // Those of a list in short are not said to be missing.
      world.goTo(DateTime.utc(2019, 6));
      await tester.pumpAndSettle();
      expect(find.text('Séismes depuis un an : 10'), findsOneWidget);
      expect(find.textContaining('Aucun événement connu'), findsNothing);

      world.goTo(DateTime.utc(2020));
      await removeTopic(tester, 'Séisme');
      await tester.tap(find.widgetWithText(ListRow, 'France'));
      await tester.pumpAndSettle();
      expect(find.text('Événements de son histoire'), findsOneWidget);
      expect(find.text('Séismes et éruptions'), findsOneWidget);
      // Of the second list only.
      expect(find.text('Afficher les 11'), findsOneWidget);
    });

    testWidgets('a failure can be retried', (tester) async {
      await start(tester);
      client.failure = const ApiUnreachable('test');
      await showTopic(tester, 'Épidémie');
      expect(find.text('Le serveur ne répond pas.'), findsOneWidget);
      client.failure = null;
      await tester.tap(find.text('Réessayer'));
      await tester.pumpAndSettle();
      expect(find.text('2 événements connus'), findsOneWidget);
    });
  });

  group('the progress', () {
    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    /// One source read this week, and one that should have been.
    Json readSources() {
      final progress = fixture('progress');
      final sources = (progress['sources']! as List<Object?>).cast<Json>();
      sources[0].addAll({'read_at': '2026-12-20T10:00:00Z', 'refresh_days': 7});
      sources[1].addAll({
        'read_at': '2026-10-02T10:00:00Z',
        'refresh_days': 30,
        'is_late': true,
      });
      sources[2].addAll({
        'read_at': '2026-12-19T10:00:00Z',
        'copied_on': '2026-12-01',
      });
      return progress;
    }

    testWidgets('says what is known of the world, only when asked', (
      tester,
    ) async {
      client.overrides['progress'] = readSources();
      await start(tester);
      expect(client.requests, isNot(contains('progress')));
      await tap(tester, find.text('Avancement'));
      expect(client.requests.last, 'progress');
      expect(find.byType(GeoMap), findsNothing);
      expect(
        find.textContaining('41 sujets pour 2 pays et territoires'),
        findsOneWidget,
      );
      expect(find.text('Sources en retard'), findsOneWidget);
      expect(find.text('En retard'), findsOneWidget);
      expect(
        find.text('Lue le 20 décembre 2026, relue tous les 7 jours'),
        findsOneWidget,
      );
      expect(
        find.text(
          'Copie du 1er décembre 2026, source injoignable, redemandée chaque jour',
        ),
        findsOneWidget,
      );

      // A sector opens on its topics, and a topic on its sources.
      expect(find.text('Scrutins'), findsNothing);
      await tap(tester, find.text('Vie politique'));
      expect(find.text('Référendums'), findsOneWidget);
      expect(find.text('1 pays sur 2'), findsWidgets);
      expect(
        find.text('À faire : aucune donnée pour l’instant'),
        findsNWidgets(2),
      );
      await tap(tester, find.text('Référendums'));
      expect(find.text('Nobody'), findsOneWidget);
      expect(find.text('Licence : CC0'), findsOneWidget);
    });

    testWidgets('details a country, and what is left to do', (tester) async {
      await start(tester);
      await tap(tester, find.text('Avancement'));
      await tap(tester, find.widgetWithText(ListRow, 'France'));
      expect(client.requests.last, 'territory-progress');
      expect(find.textContaining('12 sujets sur 41'), findsOneWidget);
      await tap(tester, find.text('Population'));
      expect(find.text('Ancien'), findsNWidgets(2)); // One is the legend.
      expect(find.textContaining('dernière donnée : 2020'), findsOneWidget);

      await tap(tester, find.text('À compléter'));
      expect(find.text('À faire'), findsWidgets);
      expect(find.text('Alliances'), findsNothing);
      // Not every country has had one.
      expect(find.text('Rien de connu'), findsNothing);

      await tap(tester, find.text('Tous les pays'));
      expect(find.text('Avancement des données par pays'), findsOneWidget);
    });

    testWidgets('starts with the open country', (tester) async {
      await start(tester);
      await openFrance(tester);
      await tap(tester, find.text('Avancement'));
      expect(find.textContaining('12 sujets sur 41'), findsOneWidget);
      await tap(tester, find.text('Carte'));
      expect(find.byType(GeoMap), findsOneWidget);
    });

    testWidgets('fits a phone, with the countries in a window', (tester) async {
      await start(tester, size: const Size(360, 740));
      await tap(tester, find.text('Avancement'));
      expect(find.widgetWithText(ListRow, 'Allemagne'), findsNothing);
      await tap(tester, find.text('Choisir un pays'));
      await tap(tester, find.widgetWithText(ListRow, 'Allemagne'));
      expect(find.text('Rechercher un pays'), findsNothing);
      expect(find.textContaining('3 sujets sur 41'), findsOneWidget);
      for (final sector in ['Territoire', 'Transports et réseaux']) {
        await tap(tester, find.text(sector));
      }
    });

    testWidgets('says that nothing is computed yet', (tester) async {
      client.overrides['progress'] = {
        ...fixture('progress'),
        'topics': <Object?>[],
        'sources': <Object?>[],
      };
      await start(tester);
      await tap(tester, find.text('Avancement'));
      expect(find.textContaining('pas encore calculé'), findsOneWidget);
    });

    testWidgets('can be asked again after a failure', (tester) async {
      client.missing.add('progress');
      await start(tester);
      await tap(tester, find.text('Avancement'));
      expect(find.byType(Failure), findsOneWidget);
      client.missing.clear();
      await tap(tester, find.text('Réessayer'));
      expect(find.text('Avancement des données par pays'), findsOneWidget);
    });
  });

  group('the race', () {
    Finder button(String label) => find.byWidgetPredicate(
      (widget) => widget is ActionButton && widget.label == label,
    );

    Finder lane(String label) => find.bySemanticsLabel(
      RegExp('^${label.replaceAll(' ', '[ \u00A0]')}\$'),
    );

    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    testWidgets('ranks the countries of today, only when asked', (
      tester,
    ) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('race'))));
      await tap(tester, find.text('Course'));
      expect(client.requests.last, 'race 2026-12-27 population');
      expect(find.byType(GeoMap), findsNothing);
      expect(lane('France, 1er, 65,3 M de personnes'), findsOneWidget);
      expect(
        find.textContaining('ceux de la carte au 27 décembre 2026'),
        findsOneWidget,
      );
      expect(find.textContaining('Source : Insee'), findsOneWidget);

      // It is not asked again on the way back.
      await tap(tester, find.text('Carte'));
      expect(find.byType(GeoMap), findsOneWidget);
      final before = client.requests.length;
      await tap(tester, find.text('Course'));
      expect(client.requests.length, before);
    });

    testWidgets('plays year after year, then stops at the last one', (
      tester,
    ) async {
      client.overrides['race'] = longRace();
      await start(tester);
      await tap(tester, find.text('Course'));
      expect(world.race.year, 2020);
      expect(lane('Pays 1, 1er, 1,20 Md de personnes'), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('^Pays 11, 11e')), findsNothing);

      await tester.tap(button('Rejouer'));
      await tester.pump();
      expect(world.race.year, 2018);
      expect(button('Pause'), findsOneWidget);
      await tester.pump(RaceController.step);
      expect(world.race.year, 2019);
      await tester.tap(button('Pause'));
      await tester.pumpAndSettle();
      expect(world.race.year, 2019);
      expect(lane('France, 1er, 1,50 Md de personnes'), findsOneWidget);
      expect(lane('Pays 1, 2e, 1,20 Md de personnes'), findsOneWidget);

      await tester.tap(button('Lire'));
      await tester.pump(RaceController.step);
      expect((world.race.year, world.race.playing), (2020, false));
      // Leaving stops it.
      world.race.play();
      await tap(tester, find.text('Carte'));
      expect(world.race.playing, isFalse);
    });

    testWidgets('follows a country, even far behind or without a figure', (
      tester,
    ) async {
      client.overrides['race'] = longRace();
      await start(tester);
      await tap(tester, find.text('Course'));
      expect(find.text('Classement de 2020'), findsOneWidget);
      expect(find.widgetWithText(ListRow, 'France'), findsNothing);
      world.race.goTo(2018);
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'franc');
      await tester.pumpAndSettle();
      expect(find.byType(ListRow), findsOneWidget);
      await tap(tester, find.widgetWithText(ListRow, 'France'));
      expect(lane('France, 12e, 5,00 M de personnes'), findsOneWidget);
      expect(
        find.text(
          '12e en 2018, 1er en 2019. Meilleur rang : 1er, pour la première '
          'fois en 2019.',
        ),
        findsOneWidget,
      );
      expect(
        find.text('Sans chiffre pendant 1 année de cette période.'),
        findsOneWidget,
      );
      world.race.goTo(2020);
      await tester.pumpAndSettle();
      expect(
        find.text('Pas de chiffre en 2020 : ce pays ne court pas.'),
        findsOneWidget,
      );
      final place = find.byKey(ValueKey(world.race.followed!.id));
      final fade = find.descendant(
        of: place,
        matching: find.byType(AnimatedOpacity),
      );
      expect(tester.widget<AnimatedOpacity>(fade).opacity, 0);

      // The map of a year of the race.
      world.race.goTo(2019);
      await tester.pumpAndSettle();
      await tap(tester, button('Voir la carte de 2019'));
      expect(find.byType(GeoMap), findsOneWidget);
      expect(world.day, DateTime.utc(2019, 7));
    });

    testWidgets('a projection is not shown as a measure', (tester) async {
      client.overrides['race'] = longRace();
      await start(tester);
      await tap(tester, find.text('Course'));
      await tap(tester, lane('Pays 2, 2e, 1,10 Md de personnes'));
      expect(find.text('Projection'), findsOneWidget);
      world.race.goTo(2019);
      await tester.pumpAndSettle();
      expect(find.text('Projection'), findsNothing);
      await tap(tester, button('Ne plus suivre'));
      expect(find.text('Classement de 2019'), findsOneWidget);
    });

    testWidgets('only offers the indicators that can be ranked', (
      tester,
    ) async {
      addLifeExpectancy(client);
      await start(tester);
      await tap(tester, find.text('Course'));
      await tap(tester, button('Population'));
      await tap(tester, find.widgetWithText(ListRow, 'Espérance de vie (ans)'));
      expect(client.requests.last, 'race 2026-12-27 life');

      // An epidemic is not.
      final indicators = client.overrides['indicators']!;
      for (final one in indicators['indicators']! as List<Object?>) {
        (one! as Json)['is_yearly'] = false;
      }
      world.clear();
      await world.start();
      await tester.pumpAndSettle();
      await tap(tester, find.text('Course'));
      expect(
        find.text('Aucun indicateur ne permet de classer les pays.'),
        findsOneWidget,
      );
    });

    testWidgets('waits for a point of view on the borders', (tester) async {
      final perspectives = fixture('perspectives');
      final rows = perspectives['rows']! as List<Object?>;
      rows.add({...rows.first! as Json, 'key': 'other', 'name': 'Other'});
      client.overrides['perspectives'] = perspectives;
      await start(tester);
      await tap(tester, find.text('Course'));
      expect(find.text('Choisir un point de vue'), findsOneWidget);
      await tap(tester, find.widgetWithText(ListRow, 'Other'));
      expect(client.requests, contains('race 2026-12-27 population'));
      expect(lane('France, 1er, 65,3 M de personnes'), findsOneWidget);
    });

    testWidgets('says when it cannot be loaded, and tries again', (
      tester,
    ) async {
      await start(tester);
      client.failure = const ApiUnreachable('down');
      await tap(tester, find.text('Course'));
      expect(find.text('Chargement impossible'), findsOneWidget);
      client.failure = null;
      await tap(tester, button('Réessayer'));
      expect(lane('France, 1er, 65,3 M de personnes'), findsOneWidget);
    });
  });

  group('the front page', () {
    Finder button(String label) => find.byWidgetPredicate(
      (widget) => widget is ActionButton && widget.label == label,
    );

    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    testWidgets('tells the story of the main ballot, only when asked', (
      tester,
    ) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('front'))));
      await showTopic(tester, 'Actualité');
      expect(
        client.requests,
        containsAll(['front 2020-01-01', 'events 2020-01-01']),
      );
      expect(find.byType(GeoMap), findsNothing);
      for (final text in [
        'Mercredi 1er janvier 2020',
        "Adoption : projet de loi sur l'eau",
        'Demonstration council, lecture définitive, 10 mars 2020',
        '1 voix pour, 1 contre, 1 abstention.',
        'Comment on en est arrivé là',
        'Rejet, Demonstration council, première lecture, 10 janvier 2020',
        'Qui a changé de vote ?',
        'De contre à pour',
        'Aussi cette semaine',
        'Adoption : proposition de loi sur les forêts',
        'Dans le monde',
        'France en chiffres',
      ]) {
        expect(find.text(text), findsOneWidget, reason: text);
      }
      expect(find.textContaining('1 personne a voté le'), findsOneWidget);
      expect(find.textContaining('Votes : Demonstration.'), findsOneWidget);

      await tap(tester, button('Son rang dans le monde'));
      expect(world.race.shown, isTrue);
      expect(
        world.race.followed?.id,
        world.front.front.value!.lead!.territoryId,
      );
    });

    testWidgets('opens its ballot seat by seat, on its day', (tester) async {
      // Not the one that would open first.
      const amendment = '7c5a63a7-54d2-4ae5-afce-7fc47bdef09b';
      final front = fixture('front');
      ((front['lead']! as Json)['ballot']! as Json)['id'] = amendment;
      client.overrides['front'] = front;
      await start(tester);
      await showTopic(tester, 'Actualité');
      await tap(tester, button('Voir le vote siège par siège'));
      expect((world.front.shown, world.hemicycle.shown), (false, true));
      expect(world.day, DateTime.utc(2020, 3, 10));
      expect(world.hemicycle.openId, amendment);
    });

    testWidgets('tells the news of the week apart from what was going on', (
      tester,
    ) async {
      final events = fixture('events');
      final first = (events['events']! as List).first as Json;
      client.overrides['events'] = {
        ...events,
        'events': [
          for (final (id, title) in [
            (901, 'Un pont ouvre'),
            (902, 'Un séisme'),
          ])
            {
              ...first,
              'id': id,
              'category': 'news',
              'category_name': 'Actualité',
              'title': title,
              'deaths': null,
              'deaths_below': null,
              'period': {
                'from': {
                  'earliest': '1980-05-28',
                  'latest': '1980-05-28',
                  'precision': 'day',
                },
                'to': {
                  'earliest': '1980-05-29',
                  'latest': '1980-05-29',
                  'precision': 'day',
                },
                'certainly_valid': true,
              },
            },
          ...events['events']! as List,
        ],
      };
      await start(tester);
      await showTopic(tester, 'Actualité');
      expect(find.text('L’actualité de la semaine'), findsOneWidget);
      expect(find.text('Un pont ouvre'), findsOneWidget);
      expect(find.text('Un séisme'), findsOneWidget);
      expect(find.textContaining('Actualité : '), findsOneWidget);

      // Without a ballot, the first one is the headline, and is not told twice.
      client.overrides['front'] = {
        ...fixture('front'),
        'lead': null,
        'others': <Object?>[],
        'sources': <Object?>[],
      };
      world
        ..goTo(DateTime.utc(1980, 6))
        ..showFront();
      await tester.pumpAndSettle();
      expect(find.text('Un pont ouvre'), findsOneWidget);
      expect(find.text('L’actualité de la semaine'), findsOneWidget);
      expect(find.text('Dans le monde, cette semaine'), findsOneWidget);
    });

    testWidgets('leads with the world when no chamber voted', (tester) async {
      client.overrides['front'] = {
        ...fixture('front'),
        'lead': null,
        'others': <Object?>[],
        'sources': <Object?>[],
      };
      await start(tester);
      await showTopic(tester, 'Actualité');
      expect(find.text('Dans le monde, en cours'), findsOneWidget);
      expect(find.text('Peste'), findsOneWidget);
      expect(find.text('Aussi à cette date'), findsOneWidget);
      expect(find.textContaining('Le vote mis en avant'), findsNothing);
      await tap(tester, button('Voir sur la carte'));
      expect(find.byType(GeoMap), findsOneWidget);

      client.overrides['events'] = {
        ...fixture('events'),
        'events': <Object?>[],
      };
      world
        ..goTo(DateTime.utc(1980, 6))
        ..showFront();
      await tester.pumpAndSettle();
      expect(
        find.text('Aucun vote ni événement connu autour du 1er juin 1980.'),
        findsOneWidget,
      );
    });

    testWidgets('says when it cannot be loaded, and tries again', (
      tester,
    ) async {
      await start(tester);
      client.failure = const ApiUnreachable('down');
      await showTopic(tester, 'Actualité');
      expect(find.text('Chargement impossible'), findsOneWidget);
      client.failure = null;
      await tap(tester, button('Réessayer'));
      expect(find.text("Adoption : projet de loi sur l'eau"), findsOneWidget);
    });

    test('puts first what starts that day, then the deadliest', () {
      final events = Events.fromJson(fixture('events')).events;
      List<String> titles(DateTime day, {int count = 5}) => [
        for (final event in mainEvents(events, day, count: count)) event.title,
      ];
      expect(titles(DateTime.utc(1980, 6)), [
        'Traité sans lieu',
        'Peste',
        'Grippe',
      ]);
      expect(titles(DateTime.utc(1980, 6, 2), count: 2), [
        'Peste',
        'Traité sans lieu',
      ]);
    });

    test('only says what the numbers say', () {
      Json ballot(int? votesFor, int? against, {bool censure = false}) => {
        ...(fixture('front')['lead']! as Json)['ballot']! as Json,
        'votes_for': votesFor,
        'votes_against': against,
        'abstentions': null,
        'is_censure': censure,
        'required': censure ? 288 : null,
      };
      String story(Json lead, [List<Json> before = const []]) => formatStory(
        Story.fromJson({
          'ballot': lead,
          'territory_id': '',
          'before': before,
          'changes': null,
        }),
      ).replaceAll('\u00A0', ' ');
      expect(
        story(ballot(291, 241), [ballot(305, 199)]),
        '291 voix pour, 241 contre. L’avance des pour est passée de 106 à 50 '
        'voix depuis le 10 mars 2020.',
      );
      expect(
        story(ballot(100, 241), [ballot(305, 199)]),
        '100 voix pour, 241 contre.',
      );
      expect(
        story(ballot(149, null, censure: true)),
        '149 voix pour la censure, il en fallait 288.',
      );
      expect(story(ballot(null, null)), 'Le décompte n’est pas publié.');
    });
  });

  group('the network', () {
    Finder button(String label) => find.byWidgetPredicate(
      (widget) => widget is ActionButton && widget.label == label,
    );

    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    testWidgets('takes the place of the map, only when asked', (tester) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('network'))));
      await showTopic(tester, 'Intérêts déclarés par les élus');
      expect(client.requests, contains('network 2020-01-01'));
      expect(find.byType(GeoMap), findsNothing);
      expect(find.textContaining('2 déclarations lues'), findsOneWidget);
      expect(find.textContaining('ne prouve pas'), findsOneWidget);

      await tap(tester, find.text('Carte'));
      expect(find.byType(GeoMap), findsOneWidget);
    });

    testWidgets('leads from an organization to a person and their votes', (
      tester,
    ) async {
      await start(tester);
      await showTopic(tester, 'Intérêts déclarés par les élus');
      await tap(tester, find.widgetWithText(ListRow, 'Demo Bank'));
      expect(
        find.text('2 personnes déclarent cette organisation.'),
        findsOneWidget,
      );
      expect(find.widgetWithText(ListRow, 'Reds'), findsNWidgets(2));
      await tap(tester, find.widgetWithText(ListRow, 'Ada'));
      expect(client.requests, contains('declaration 2020-01-01'));
      expect(client.requests, contains('votes'));
      expect(
        find.widgetWithText(ListRow, 'Budget 2020 (demo)'),
        findsOneWidget,
      );
      await tap(tester, find.widgetWithText(ListRow, 'Reds'));
      expect(find.text('2 membres dans ce réseau.'), findsOneWidget);

      await tap(tester, button('Retour'));
      expect(find.widgetWithText(ListRow, 'Demo Bank'), findsOneWidget);
      await tap(tester, button('Tout le réseau'));
      expect(find.text('Réseau au 1er janvier 2020'), findsOneWidget);
    });

    testWidgets('keeps one chamber and one kind of interest', (tester) async {
      final network = fixture('network');
      (network['organizations']! as List<Object?>).add({
        'name': 'Demo Club',
        'links': [
          {'person': 0, 'kind': 'volunteering'},
          {'person': 1, 'kind': 'leadership'},
        ],
      });
      client.overrides['network'] = network;
      await start(tester);
      await showTopic(tester, 'Intérêts déclarés par les élus');
      final club = find.widgetWithText(ListRow, 'Demo Club');
      expect(club, findsNothing);
      await tap(tester, find.text('Tous les intérêts'));
      await tap(tester, club);
      expect(find.text('Reds · Fonctions bénévoles'), findsOneWidget);
      // Only one person is left with this kind.
      await tap(tester, find.text('Bénévolat'));
      expect(club, findsNothing);
      expect(find.textContaining('Aucune organisation'), findsOneWidget);
    });

    testWidgets('follows the day, and never keeps the links of another', (
      tester,
    ) async {
      await start(tester);
      await showTopic(tester, 'Intérêts déclarés par les élus');
      await tap(tester, find.widgetWithText(ListRow, 'Demo Bank'));
      final late = client.hold['1980-06-01'] = Completer();
      world.goTo(DateTime.utc(1980, 6));
      await tester.pump();
      expect(find.text('Réseau au 1er juin 1980'), findsOneWidget);
      expect(find.text('Demo Bank'), findsNothing);
      late.complete();
      await tester.pumpAndSettle();
      expect(client.requests, contains('network 1980-06-01'));
    });

    testWidgets('has its days before a perspective is chosen', (tester) async {
      final perspectives = fixture('perspectives');
      final rows = perspectives['rows']! as List<Object?>;
      rows.add({...rows.first! as Json, 'key': 'other', 'name': 'Autre'});
      client.overrides['perspectives'] = perspectives;
      await start(tester);
      expect(find.byType(TimeCursor), findsNothing);
      await showTopic(tester, 'Intérêts déclarés par les élus');
      expect(find.byType(TimeCursor), findsOneWidget);
      world.goTo(DateTime.utc(2019, 3, 2));
      await tester.pumpAndSettle();
      expect(client.requests.last, 'network 2019-03-02');
    });

    testWidgets('a person is found by their name', (tester) async {
      await start(tester);
      await showTopic(tester, 'Intérêts déclarés par les élus');
      expect(find.widgetWithText(ListRow, 'Ben'), findsNothing);
      await tester.enterText(find.byType(InputField), 'bén');
      await tester.pumpAndSettle();
      expect(find.widgetWithText(ListRow, 'Ben'), findsOneWidget);
      expect(find.widgetWithText(ListRow, 'Demo Bank'), findsNothing);
    });

    testWidgets('a failure can be retried', (tester) async {
      await start(tester);
      client.failure = const ApiUnreachable('test');
      await showTopic(tester, 'Intérêts déclarés par les élus');
      expect(find.text('Le serveur ne répond pas.'), findsOneWidget);
      client.failure = null;
      await tap(tester, find.text('Réessayer'));
      expect(find.widgetWithText(ListRow, 'Demo Bank'), findsOneWidget);
    });
  });

  group('the half circle', () {
    Future<void> tap(WidgetTester tester, Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.pumpAndSettle();
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    /// The seat at the left end: the only one of the Blues.
    Future<void> tapFirstSeat(WidgetTester tester) async {
      final circle = find.bySemanticsLabel(RegExp('Hémicycle de'));
      final box = tester.getRect(circle);
      await tester.tapAt(box.bottomLeft + Offset(box.width * 0.04, -12));
      await tester.pumpAndSettle();
    }

    testWidgets('shows the ballot with published votes first', (tester) async {
      await start(tester);
      expect(client.requests, isNot(contains(startsWith('chambers'))));
      await showTopic(tester, 'Votes au parlement');
      expect(client.requests, contains('chambers 2020-01-01'));
      expect(client.requests.last, 'ballots');
      expect(find.byType(GeoMap), findsNothing);
      expect(
        find.bySemanticsLabel(RegExp('Hémicycle de 3 sièges')),
        findsOneWidget,
      );
      expect(find.text('Pour (1)'), findsOneWidget);
      expect(find.textContaining('de gauche à droite'), findsOneWidget);

      await tap(tester, find.text('Par groupe'));
      expect(find.text('Reds (2)'), findsOneWidget);

      // One subject takes the place of another.
      await showTopic(tester, 'Intérêts déclarés par les élus');
      expect(find.text('Par groupe'), findsNothing);
      await tap(tester, find.text('Carte'));
      expect(find.byType(GeoMap), findsOneWidget);
    });

    testWidgets('the room has the layout of its chamber', (tester) async {
      client.overrides['ballots'] = fixture('ballots')
        ..['chamber_layout'] = 'benches';
      await start(tester);
      await showTopic(tester, 'Votes au parlement');
      expect(
        find.bySemanticsLabel(RegExp('Salle de 3 sièges')),
        findsOneWidget,
      );
      expect(find.textContaining('forme de la salle'), findsNothing);
      expect(find.textContaining('de gauche à droite'), findsNothing);
    });

    testWidgets('as many votes as names', (tester) async {
      await start(tester);
      await showTopic(tester, 'Votes au parlement');
      expect(find.textContaining('diffèrent un peu'), findsNothing);
    });

    testWidgets('more votes than names', (tester) async {
      client.overrides['ballots'] = fixture('ballots')..['votes_for'] = 2;
      await start(tester);
      await showTopic(tester, 'Votes au parlement');
      expect(find.textContaining('diffèrent un peu'), findsOneWidget);
    });

    testWidgets('an abstention is a vote on both sides if not counted', (
      tester,
    ) async {
      client.overrides['ballots'] = fixture('ballots')
        ..['votes_for'] = 2
        ..['votes_against'] = 2
        ..['abstentions'] = null;
      await start(tester);
      await showTopic(tester, 'Votes au parlement');
      expect(find.textContaining('diffèrent un peu'), findsNothing);
    });

    testWidgets('a room without a known layout says so', (tester) async {
      client.overrides['ballots'] = fixture('ballots')..['chamber_layout'] = '';
      await start(tester);
      await showTopic(tester, 'Votes au parlement');
      expect(find.textContaining('n’est pas connue'), findsOneWidget);
    });

    testWidgets('someone is followed from their seat', (tester) async {
      await start(tester);
      await showTopic(tester, 'Votes au parlement');
      await tapFirstSeat(tester);
      expect(find.text('Cleo'), findsOneWidget);
      expect(find.text('Blues · Contre'), findsOneWidget);

      final empty = fixture('ballots');
      empty['votes'] = <Object?>[];
      client.overrides['ballots'] = empty;
      await tap(tester, find.widgetWithText(ListRow, 'Amendment (demo)'));
      expect(find.text('Cleo'), findsOneWidget);
      expect(
        find.text('N’est pas dans la liste de ce scrutin.'),
        findsOneWidget,
      );
      await tap(tester, find.text('Votes et intérêts de Cleo'));
      expect(client.requests, contains('votes'));
    });

    testWidgets('a day without ballots, and a failure, are said', (
      tester,
    ) async {
      client.overrides['chambers'] = {'at': '', 'chambers': <Object?>[]};
      await start(tester);
      await showTopic(tester, 'Votes au parlement');
      expect(find.text('Aucun scrutin connu à cette date.'), findsOneWidget);

      client.failure = const ApiUnreachable('test');
      world.goTo(DateTime.utc(2020, 6));
      await tester.pumpAndSettle();
      expect(find.text('Le serveur ne répond pas.'), findsOneWidget);
      client
        ..failure = null
        ..overrides.clear();
      await tap(tester, find.text('Réessayer'));
      expect(find.text('Pour (1)'), findsOneWidget);
    });
  });

  testWidgets('the appearance changes from its dialog', (tester) async {
    await start(tester);
    await tester.tap(find.text('Apparence'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sombre'));
    await tester.tap(find.text('Sépia'));
    await tester.pumpAndSettle();
    final context = tester.element(find.byType(ThemeSettingsView));
    expect(Theme.of(context).brightness, Brightness.dark);
    expect(ThemeTokens.of(context).radius, WorkspaceThemes.sepia.radius);
  });

  testWidgets('there is no choice of a language while there is only one', (
    tester,
  ) async {
    await start(tester);
    expect(find.byIcon(Icons.translate), findsNothing);
  });

  testWidgets('another language changes the texts and asks for its names', (
    tester,
  ) async {
    await start(tester, languages: Language.values);
    await openFrance(tester);
    final opened = world.openId;
    expect(find.text('Carte'), findsNothing);
    await tester.tap(find.byIcon(Icons.translate));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ListRow, 'Français'));
    await tester.pumpAndSettle();
    expect(find.text('Carte'), findsOneWidget);
    expect(find.text('Map'), findsNothing);
    expect(client.languages['map'], 'fr');
    expect(client.languages['territories'], 'fr');
    expect(world.openId, opened);
  });

  /// What is on the screen and looks French.
  Set<String> french(WidgetTester tester) => {
    for (final text in tester.widgetList<RichText>(
      find.byType(RichText, skipOffstage: false),
    ))
      if (RegExp(
        r'[àâçèêëîïôûùœ]|\b(les?|la|des|du|une?|est|sur|aucune?|pour|dans|au|et|avec)\b',
        caseSensitive: false,
      ).hasMatch(text.text.toPlainText()))
        text.text.toPlainText(),
  };

  testWidgets('nothing stays in French but the words of the sources', (
    tester,
  ) async {
    client.politics = true;
    await start(tester, languages: [Language.english]);
    void look(String where) {
      expect(tester.takeException(), isNull, reason: where);
      expect(
        french(tester).where(
          (text) => !RegExp(
            'exemple|Modèle|physicienne|Centrale du Fleuve|Barrage|'
            'électricité est produite|^Œuvres|Un inconnu',
          ).hasMatch(text),
        ),
        isEmpty,
        reason: where,
      );
    }

    look('the map');
    for (final topic in [...world.offered]) {
      if (topic.kind == TopicKind.profile || !topic.isKnown) continue;
      await showTopic(tester, original(topic.name));
      look(topic.name);
    }
    await start(tester, languages: [Language.english]);
    await openFrance(tester);
    look('France');
    expect(find.text('Population'), findsWidgets);
  });

  testWidgets('the lists of what is on the map follow the language', (
    tester,
  ) async {
    await start(tester, languages: [Language.english]);
    for (final (topic, title) in [
      ('Travaux publics', 'Public works on 1 January 2020'),
      ('Grandes sociétés', 'Companies on 1 January 2020'),
      ('Lieux de pouvoir', 'Seats of power on 1 January 2020'),
    ]) {
      await showTopic(tester, topic);
      expect(find.text(title), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('the pages of politics follow the language', (tester) async {
    client.politics = true;
    await start(tester, languages: [Language.english]);
    for (final (topic, expected) in [
      (
        'Actualité',
        [
          'Wednesday 1 January 2020',
          "Adopted: projet de loi sur l'eau",
          '1 vote for, 1 against, 1 abstention.',
          'From against to for',
          'France in figures',
        ],
      ),
      (
        'Intérêts déclarés par les élus',
        ['Network on 1 January 2020', 'Holdings'],
      ),
      ('Votes au parlement', ['By group', 'All the details']),
      ('Élections', ['Elections on 1 January 2020', 'All elections']),
    ]) {
      await showTopic(tester, topic);
      for (final text in expected) {
        expect(find.text(text), findsWidgets, reason: text);
      }
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('a law and its ballots follow the language', (tester) async {
    client.politics = true;
    await start(tester, languages: [Language.english]);
    await openFrance(tester);
    expect(find.text('Bills under consideration'), findsOneWidget);
    final law = find.textContaining('Law no. 2020-1 · signed on 15 March 2020');
    await tester.ensureVisible(law);
    await tester.pumpAndSettle();
    await tester.tap(law);
    await tester.pumpAndSettle();
    expect(find.text('What the official summary says'), findsOneWidget);
    expect(find.text('Its votes (2)'), findsOneWidget);
  });

  testWidgets('the name of the territory entered is translated too', (
    tester,
  ) async {
    await start(tester, languages: Language.values);
    await openFrance(tester);
    world.enter(
      Division.fromJson({
        'perspective': 'regions',
        'name': 'Régions',
        'territories': 13,
      }),
    );
    await tester.pumpAndSettle();
    client.overrides['france-2020'] = {
      ...fixture('france-2020'),
      'names': ['Frankreich'],
    };
    LanguageScope.of(tester.element(find.byType(LinesBar)))
        .choose(Language.french);
    await tester.pumpAndSettle();
    expect(world.inside!.names.known, ['Frankreich']);
  });

  for (final theme in themes) {
    for (final mode in [ThemeMode.light, ThemeMode.dark]) {
      for (final size in const [Size(1280, 900), Size(390, 800)]) {
        testWidgets('is accessible: ${theme.id}, ${mode.name}, ${size.width}', (
          tester,
        ) async {
          final semantics = tester.ensureSemantics();
          client.politics = true;
          addLifeExpectancy(client);
          await start(
            tester,
            size: size,
            settings: ThemeSettings(themeId: theme.id, mode: mode),
          );
          Future<void> check() async {
            expect(tester.takeException(), isNull);
            await expectLater(
              tester,
              meetsGuideline(labeledTapTargetGuideline),
            );
            await expectLater(tester, meetsGuideline(textContrastGuideline));
          }

          await check();
          await openFrance(tester);
          await check();
          await showTopic(tester, 'Travaux publics');
          await check();
          final town = find.widgetWithText(ListRow, 'Ville-Exemple');
          await tester.ensureVisible(town);
          await tester.pumpAndSettle();
          await tester.tap(town);
          await tester.pumpAndSettle();
          await check();
          await showTopic(tester, 'Grandes sociétés');
          await check();
          final company = find.widgetWithText(ListRow, 'Moulins Durand');
          await tester.ensureVisible(company);
          await tester.pumpAndSettle();
          await tester.tap(company);
          await tester.pumpAndSettle();
          await check();
          await showTopic(tester, 'Lieux de pouvoir');
          await check();
          await showTopic(tester, 'Intérêts déclarés par les élus');
          await check();
          final bank = find.widgetWithText(ListRow, 'Demo Bank');
          await tester.ensureVisible(bank);
          await tester.pumpAndSettle();
          await tester.tap(bank);
          await tester.pumpAndSettle();
          await check();
          world.network.lookAt(world.network.part!.shared.keys.first);
          await tester.pumpAndSettle();
          await check();
          await showTopic(tester, 'Votes au parlement');
          await check();
          world.hemicycle
            ..colour(byGroup: true)
            ..followPerson(world.hemicycle.ballot.value!.votes.first);
          await tester.pumpAndSettle();
          await check();
          client.overrides['race'] = longRace();
          await tester.ensureVisible(find.text('Course'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Course'));
          await tester.pumpAndSettle();
          await check();
          world.race
            ..goTo(2018)
            ..followCountry(world.race.race.value!.runners.last.id);
          await tester.pumpAndSettle();
          await check();
          await showTopic(tester, 'Actualité');
          await check();
          semantics.dispose();
        });
      }
    }
  }
}
