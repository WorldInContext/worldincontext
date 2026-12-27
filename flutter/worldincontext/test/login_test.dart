import 'dart:convert';
import 'dart:io';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:worldincontext/src/api.dart';
import 'package:worldincontext/src/app.dart';
import 'package:worldincontext/src/config.dart';
import 'package:worldincontext/src/login_screen.dart';
import 'package:worldincontext/src/world_controller.dart';

String fixture(String name) =>
    File('test/fixtures/$name.json').readAsStringSync();

/// The API with authentication, and one account: `ada` / `right`.
class FakeApi {
  /// False once the server has closed the session.
  bool open = false;
  final routes = <String>[];

  /// The answer to the next sign-in, instead of the normal one.
  http.Response? login;

  Future<http.Response> answer(http.Request request) async {
    final route = request.url.path;
    routes.add(route);
    switch (route) {
      case '/v1/auth/login':
        if (login case final answer?) return answer;
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (body case {'username': 'ada', 'password': 'right'}) {
          open = true;
          return _ok(fixture('tokens'));
        }
        return error(401, 'invalid_credentials');
      case '/v1/auth/refresh':
        return open
            ? _ok(fixture('tokens'))
            : error(401, 'invalid_refresh_token');
      case '/v1/auth/logout':
        open = false;
        return http.Response('', 204);
    }
    if (!open || !request.headers.containsKey('Authorization')) {
      return error(401, 'unauthenticated');
    }
    return _ok(
      fixture(switch (route) {
        '/v1/queries/perspectives' => 'perspectives',
        '/v1/indicators' => 'indicators',
        '/v1/timeline' => 'timeline',
        '/v1/map' => 'map-2020',
        _ => 'france-2020',
      }),
    );
  }

  static http.Response _ok(String body) =>
      http.Response.bytes(utf8.encode(body), 200);

  static http.Response error(
    int status,
    String code, [
    Map<String, String> headers = const {},
  ]) => http.Response(
    jsonEncode({
      'error': {'code': code, 'message': ''},
    }),
    status,
    headers: headers,
  );
}

void main() {
  late FakeApi api;
  late MemoryTokenStore store;
  late WorldController world;

  setUp(() {
    api = FakeApi();
    store = MemoryTokenStore();
  });

  Future<void> start(
    WidgetTester tester, {
    Size size = const Size(1280, 900),
    ThemeSettings settings = const ThemeSettings(),
  }) async {
    tester.view
      ..physicalSize = size
      ..devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    ApiClient client([ApiSession? session]) => ApiClient(
      Uri.parse('http://localhost'),
      httpClient: MockClient(api.answer),
      session: session,
    );
    final session = ApiSession(client(), store: store);
    await session.restore();
    world = WorldController(
      WorldApi(client(session)),
      today: DateTime.utc(2026, 12, 27),
    );
    await tester.pumpWidget(
      WorldApp(
        themes: ThemeController(themes: themes, settings: settings),
        session: session,
        world: world,
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> signIn(WidgetTester tester, String password) async {
    await tester.enterText(find.byType(EditableText).first, ' ada ');
    await tester.enterText(find.byType(EditableText).last, password);
    await tester.tap(find.text('Se connecter'));
    await tester.pumpAndSettle();
  }

  final france = find.widgetWithText(ListRow, 'France');

  testWidgets('the map opens after signing in, and closes after signing out', (
    tester,
  ) async {
    await start(tester);
    expect(find.text('Connexion'), findsOneWidget);
    expect(france, findsNothing);
    await signIn(tester, 'right');
    expect(france, findsOneWidget);
    expect(store.token, isNotNull);

    await tester.tap(find.bySemanticsLabel('Se déconnecter'));
    await tester.pumpAndSettle();
    expect(find.text('Connexion'), findsOneWidget);
    expect(api.routes.last, '/v1/auth/logout');
    expect(store.token, isNull);
    expect(world.map.value, isNull);
  });

  testWidgets('a wrong password is explained and can be corrected', (
    tester,
  ) async {
    await start(tester);
    await signIn(tester, 'wrong');
    expect(find.text('Identifiant ou mot de passe incorrect.'), findsOneWidget);
    final password = tester.widget<EditableText>(
      find.byType(EditableText).last,
    );
    expect(password.focusNode.hasFocus, isTrue);
    expect(password.controller.text, isEmpty);
    await signIn(tester, 'right');
    expect(france, findsOneWidget);
  });

  testWidgets('nothing is sent without a password', (tester) async {
    await start(tester);
    await signIn(tester, '');
    expect(find.text('Ce champ est obligatoire.'), findsOneWidget);
    expect(api.routes, isNot(contains('/v1/auth/login')));
  });

  testWidgets('says how long to wait after too many attempts', (tester) async {
    api.login = FakeApi.error(429, 'too_many_attempts', {'retry-after': '90'});
    await start(tester);
    await signIn(tester, 'right');
    expect(find.text("Trop d'essais. Réessayez dans 2 min."), findsOneWidget);
  });

  testWidgets('the session of the last time opens the map', (tester) async {
    api.open = true;
    store.token = 'kept';
    await start(tester);
    expect(france, findsOneWidget);
    expect(api.routes.first, '/v1/auth/refresh');
  });

  testWidgets('a session closed by the server goes back to the login', (
    tester,
  ) async {
    await start(tester);
    await signIn(tester, 'right');
    await tester.tap(find.text('Apparence'));
    await tester.pumpAndSettle();
    api.open = false;
    world.goTo(DateTime.utc(1980));
    await tester.pumpAndSettle();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(ThemeSettingsView), findsNothing);
    expect(find.textContaining('Votre session est terminée.'), findsOneWidget);
  });

  for (final theme in themes) {
    for (final mode in [ThemeMode.light, ThemeMode.dark]) {
      testWidgets('is accessible: ${theme.id}, ${mode.name}', (tester) async {
        final semantics = tester.ensureSemantics();
        await start(
          tester,
          size: const Size(390, 800),
          settings: ThemeSettings(themeId: theme.id, mode: mode),
        );
        await signIn(tester, 'wrong');
        expect(tester.takeException(), isNull);
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        semantics.dispose();
      });
    }
  }
}
