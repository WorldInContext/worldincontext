import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:worldincontext/src/api.dart';
import 'package:worldincontext/src/app.dart';
import 'package:worldincontext/src/config.dart';
import 'package:worldincontext/src/world_controller.dart';

typedef Json = Map<String, Object?>;

Json fixture(String name) =>
    jsonDecode(File('test/fixtures/$name.json').readAsStringSync()) as Json;

/// Answers with the fixtures. [hold] keeps the answers for a day until it completes.
class FakeClient implements ApiClient {
  final requests = <String>[];
  final hold = <String, Completer<void>>{};
  final overrides = <String, Json>{};
  ApiException? failure;
  bool politics = false;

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
  }) async {
    final day = query['at'] ?? '';
    final kind = path.length > 3 ? path.last : path[1];
    requests.add('$kind $day'.trim());
    await hold[day]?.future;
    if (failure case final failure?) throw failure;
    final year = day.split('-').first;
    final name = switch (kind) {
      'queries' => 'perspectives',
      'timeline' => 'timeline',
      'map' => year == '2020' ? 'map-2020' : 'map-1980',
      'territories' => 'france-$year',
      _ => kind,
    };
    if (kind == 'parliament' && !politics) {
      throw const ApiErrorResponse(
        status: 404,
        code: 'profile_unavailable',
        message: '',
      );
    }
    if (name == 'france-1995') {
      throw const ApiErrorResponse(
        status: 404,
        code: 'profile_unavailable',
        message: '',
      );
    }
    return decode(overrides[name] ?? fixture(name));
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
      WorldApp(themes: appearance, session: session, world: world),
    );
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

    await tap(find.widgetWithText(ListRow, 'Budget 2020 (demo)'));
    expect(find.text('Ben'), findsNothing);
    await tap(find.widgetWithText(ListRow, 'Reds'));
    expect(
      find.text('A déclaré ensuite avoir voulu voter : pour'),
      findsOneWidget,
    );
    await tap(find.widgetWithText(ListRow, 'Ada'));
    expect(find.textContaining('Derniers votes jusqu’au'), findsOneWidget);
    expect(client.requests.last, 'votes');
    expect(tester.takeException(), isNull);
  });

  testWidgets('a sitting shows its agenda and its report', (tester) async {
    client.politics = true;
    await start(tester);
    await openFrance(tester);
    final row = find.widgetWithText(ListRow, 'First sitting (demo)');
    await tester.ensureVisible(row);
    await tester.pumpAndSettle();
    await tester.tap(row);
    await tester.pumpAndSettle();
    expect(find.text('• Questions'), findsOneWidget);
    expect(find.text('I support this budget.'), findsOneWidget);
    expect(find.text('Lire la suite'), findsNothing);
  });

  testWidgets('a territory without a profile cannot be opened', (tester) async {
    await start(tester);
    await tester.tap(find.widgetWithText(ListRow, 'Allemagne'));
    await tester.pumpAndSettle();
    expect(world.openId, isNull);
    expect(client.requests, ['queries', 'timeline', 'map 2020-01-01']);
  });

  testWidgets('a profile refused after a change of date is explained', (
    tester,
  ) async {
    await start(tester);
    await openFrance(tester);
    world.goTo(DateTime.utc(1995));
    await tester.pumpAndSettle();
    expect(find.text('France'), findsOneWidget);
    expect(find.text('Pas de fiche à cette date'), findsOneWidget);
    expect(find.textContaining('personnes'), findsNothing);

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
    final figure = (json['figures']! as List<Object?>).first! as Json;
    figure
      ..['value'] = null
      ..['status'] = 'not_collected';
    client.overrides['france-2020'] = json;
    await start(tester);
    await openFrance(tester);
    expect(find.text('Non collecté'), findsOneWidget);
    expect(find.textContaining('personnes'), findsOneWidget);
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
    final figures = json['figures']! as List<Object?>;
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
    (json['figures']! as List<Object?>).removeAt(0);
    (json['coverage']! as Json)
      ..['capabilities'] = <String>[]
      ..['last_day'] = '2020-12-31';
    client.overrides['france-2020'] = json;
    final map = fixture('map-2020');
    final feature = (map['features']! as List<Object?>).first! as Json;
    ((feature['properties']! as Json)['coverage']! as Json)
      ..['status'] = 'unavailable'
      ..['capabilities'] = <String>[]
      ..['last_day'] = '2020-12-31';
    client.overrides['map-2020'] = map;
    await start(tester);
    expect(find.text('Plus ancien'), findsOneWidget);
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
    for (final figure in json['figures']! as List<Object?>) {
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
      'profiles': <Object?>[],
    };
    await start(tester);
    expect(world.day, DateTime.utc(2024, 12, 31));
    expect(world.shortcuts, [1, 500, 1000, 1500, 1800, 1900, 2024]);
    await tester.enterText(find.byType(TextField), '117');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.text('Territoires au 1er janvier 117'), findsOneWidget);
    expect(client.requests.last, 'map 0117-01-01');
  });

  testWidgets('without borders there is no cursor', (tester) async {
    client.overrides['timeline'] = {
      'first_day': null,
      'last_day': null,
      'start_day': null,
      'profiles': <Object?>[],
    };
    await start(tester);
    expect(find.byType(TimeCursor), findsNothing);
    expect(world.day, DateTime.utc(2026, 12, 27));
  });

  testWidgets('the shortcuts lead to the profiles', (tester) async {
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
      find.text('Frontières : Old Atlas 1.2, CC BY 4.0 (repaired)'),
      findsOneWidget,
    );
    await tester.tap(find.bySemanticsLabel('À propos de la carte'));
    await tester.pumpAndSettle();
    expect(find.textContaining('https://example.org/atlas'), findsOneWidget);
    expect(find.text('Voir la source'), findsOneWidget);
  });

  testWidgets('the user chooses between several perspectives', (tester) async {
    Json row(String name) => {'key': name, 'name': name, 'description': ''};
    client.overrides['perspectives'] = {
      'rows': [row('A'), row('B')],
    };
    await start(tester);
    expect(client.requests, ['queries']);
    await tester.tap(find.text('B'));
    await tester.pumpAndSettle();
    expect(client.requests, ['queries', 'timeline', 'map 2020-01-01']);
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

  for (final theme in themes) {
    for (final mode in [ThemeMode.light, ThemeMode.dark]) {
      for (final size in const [Size(1280, 900), Size(390, 800)]) {
        testWidgets('is accessible: ${theme.id}, ${mode.name}, ${size.width}', (
          tester,
        ) async {
          final semantics = tester.ensureSemantics();
          client.politics = true;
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
          semantics.dispose();
        });
      }
    }
  }
}
