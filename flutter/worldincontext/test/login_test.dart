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
import 'package:worldincontext/src/email_form.dart';
import 'package:worldincontext/src/languages.dart';
import 'package:worldincontext/src/login_screen.dart';
import 'package:worldincontext/src/provider_sign_in.dart';
import 'package:worldincontext/src/second_factor.dart';
import 'package:worldincontext/src/world_controller.dart';

String fixture(String name) =>
    File('test/fixtures/$name.json').readAsStringSync();

/// The API with authentication, and one account: `ada` / `right`.
class FakeApi {
  /// False once the server has closed the session.
  bool open = false;
  final routes = <String>[];

  bool canSignUp = false;
  bool hasEmails = false;

  /// Whether the account asks for a code. The right one is always `123456`.
  bool hasSecondFactor = false;

  /// The last body sent.
  Object? sent;

  /// The answer to the next sign-in, instead of the normal one.
  http.Response? login;

  Future<http.Response> answer(http.Request request) async {
    final route = request.url.path;
    routes.add(route);
    if (request.body.isNotEmpty) sent = jsonDecode(request.body);
    switch (route) {
      case '/v1/auth/options':
        return _ok(
          jsonEncode({
            'sign_up': canSignUp,
            'emails': hasEmails,
            'providers': [
              {'id': 'google', 'name': 'Google'},
            ],
          }),
        );
      case '/v1/auth/signup':
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (body['username'] == 'ada') return error(409, 'username_taken');
        open = true;
        return _ok(fixture('tokens'));
      case '/v1/auth/providers/google/authorize':
        return _ok(jsonEncode({'url': 'https://id.example/page'}));
      case '/v1/auth/providers/google/login':
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (body['code'] != 'good') return error(403, 'no_account');
        open = true;
        return _ok(fixture('tokens'));
      case '/v1/auth/login':
        if (login case final answer?) return answer;
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (body case {'username': 'ada', 'password': 'right'}) {
          if (hasSecondFactor) {
            const waiting = {'second_factor_token': 'token', 'expires_in': 600};
            return http.Response(jsonEncode(waiting), 202);
          }
          open = true;
          return _ok(fixture('tokens'));
        }
        return error(401, 'invalid_credentials');
      case '/v1/auth/email-links':
        return http.Response('', 202);
      case '/v1/auth/email-links/login' || '/v1/auth/email-links/password':
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (body['token'] != 'good') return error(410, 'invalid_link');
        if (body['new_password'] == 'weak') return error(422, 'weak_password');
        open = true;
        return _ok(fixture('tokens'));
      case '/v1/auth/email' || '/v1/auth/email/verify':
        if (!request.headers.containsKey('Authorization')) {
          return error(401, 'unauthenticated');
        }
        final body = jsonDecode(request.body) as Map<String, Object?>;
        return body['current_password'] == 'wrong'
            ? error(401, 'invalid_credentials')
            : http.Response('', 204);
      case '/v1/auth/second-factor/login':
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (body['second_factor_token'] != 'token') {
          return error(410, 'invalid_challenge');
        }
        if (body['code'] != '123456') return error(422, 'wrong_code');
        open = true;
        return _ok(fixture('tokens'));
      case '/v1/auth/second-factor':
        return _ok(
          jsonEncode({
            'enabled': hasSecondFactor,
            'recovery_codes_left': hasSecondFactor ? 10 : 0,
            'has_password': true,
          }),
        );
      case '/v1/auth/second-factor/setup':
        return _ok(
          jsonEncode({
            'secret': 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP',
            'url': 'otpauth://totp/WorldInContext:ada?secret=JBSWY3DPEHPK3PXP',
          }),
        );
      case '/v1/auth/second-factor/activate' ||
          '/v1/auth/second-factor/deactivate':
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (body['current_password'] == 'wrong') {
          return error(401, 'invalid_credentials');
        }
        if (body['code'] != '123456') return error(422, 'wrong_code');
        hasSecondFactor = !hasSecondFactor;
        if (!hasSecondFactor) return http.Response('', 204);
        return _ok(
          jsonEncode({
            'recovery_codes': ['11112222', '33334444'],
          }),
        );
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
    List<Language> languages = const [Language.french],
    ProviderSignIn Function(ApiSession session)? browser,
    Uri? address,
    EmailLink? link,
    String? view,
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
    final providers = browser?.call(session);
    if (address != null) await providers?.comeBack(address);
    world = WorldController(
      WorldApi(client(session)),
      today: DateTime.utc(2026, 12, 27),
    );
    await tester.pumpWidget(
      WorldApp(
        themes: ThemeController(themes: themes, settings: settings),
        languages: LanguageController(offered: languages),
        session: session,
        world: world,
        providers: providers,
        link: link,
        view: view == null ? providers?.view : Uri.parse(view),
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
    expect(api.routes, contains('/v1/auth/logout'));
    expect(store.token, isNull);
    expect(world.map.value, isNull);
  });

  testWidgets('the language can be chosen before signing in, on a phone too', (
    tester,
  ) async {
    await start(tester, size: const Size(390, 800), languages: Language.values);
    expect(find.text('Username'), findsOneWidget);
    await tester.tap(find.byIcon(Icons.translate));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ListRow, 'Français'));
    await tester.pumpAndSettle();
    expect(find.text('Identifiant'), findsOneWidget);
    expect(tester.takeException(), isNull);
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

  testWidgets('creates an account if the API allows it', (tester) async {
    await start(tester);
    expect(find.text('Créer un compte'), findsNothing);

    api.canSignUp = true;
    await tester.pumpWidget(const SizedBox());
    await start(tester);
    await tester.tap(find.text('Créer un compte'));
    await tester.pumpAndSettle();
    expect(find.text('Se connecter'), findsNothing);
    Future<void> create(String name) async {
      await tester.enterText(find.byType(EditableText).first, name);
      await tester.enterText(find.byType(EditableText).last, 'correct horse');
      await tester.tap(find.text('Créer le compte'));
      await tester.pumpAndSettle();
    }

    await create('ada');
    expect(find.text('Cet identifiant est déjà pris.'), findsOneWidget);
    await create('grace');
    expect(france, findsOneWidget);
  });

  group('by e-mail', () {
    setUp(() => api.hasEmails = true);

    Future<void> tap(WidgetTester tester, String label) async {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }

    testWidgets('is only offered if the API sends e-mails', (tester) async {
      api.hasEmails = false;
      await start(tester);
      expect(find.text('Recevoir un lien par e-mail'), findsNothing);
      expect(find.text('Mot de passe oublié'), findsNothing);
      await signIn(tester, 'right');
      expect(find.bySemanticsLabel('Ajouter mon adresse e-mail'), findsNothing);
    });

    for (final (button, kind) in [
      ('Recevoir un lien par e-mail', 'sign_in'),
      ('Mot de passe oublié', 'reset_password'),
    ]) {
      testWidgets('asks for a link: $kind', (tester) async {
        await start(tester);
        await tap(tester, button);
        await tap(tester, 'Recevoir un lien');
        expect(find.text('Ce champ est obligatoire.'), findsOneWidget);
        await tester.enterText(find.byType(EditableText), ' ada@example.org ');
        await tap(tester, 'Recevoir un lien');
        expect(api.sent, {'kind': kind, 'email': 'ada@example.org'});
        // Nobody learns whether the address is known.
        expect(find.textContaining('Si un compte utilise'), findsOneWidget);
        await tap(tester, 'Revenir au mot de passe');
        await signIn(tester, 'right');
        expect(france, findsOneWidget);
      });
    }

    testWidgets('a link signs in, but not by itself', (tester) async {
      await start(tester, link: const EmailLink(LinkKind.signIn, 'good'));
      expect(api.routes, isNot(contains('/v1/auth/email-links/login')));
      await tap(tester, 'Me connecter');
      expect(france, findsOneWidget);
    });

    testWidgets('an old link leads to the login', (tester) async {
      await start(tester, link: const EmailLink(LinkKind.signIn, 'old'));
      await tap(tester, 'Me connecter');
      expect(find.textContaining('ne fonctionne plus'), findsOneWidget);
      await tap(tester, 'Ne pas utiliser ce lien');
      expect(find.byType(LoginScreen), findsOneWidget);
    });

    testWidgets('replaces a forgotten password', (tester) async {
      await start(
        tester,
        link: const EmailLink(LinkKind.resetPassword, 'good'),
      );
      await tester.enterText(find.byType(EditableText), 'weak');
      await tap(tester, 'Enregistrer');
      expect(find.textContaining('plus difficile à deviner'), findsOneWidget);
      await tester.enterText(find.byType(EditableText), 'battery staple');
      await tap(tester, 'Enregistrer');
      expect(api.sent, {'token': 'good', 'new_password': 'battery staple'});
      expect(france, findsOneWidget);
    });

    testWidgets('an address is added with the password', (tester) async {
      await start(tester);
      await signIn(tester, 'right');
      await tester.tap(find.bySemanticsLabel('Ajouter mon adresse e-mail'));
      await tester.pumpAndSettle();
      final fields = find.descendant(
        of: find.byType(EmailForm),
        matching: find.byType(EditableText),
      );
      await tester.enterText(fields.at(0), 'ada@example.org');
      await tester.enterText(fields.at(1), 'wrong');
      await tap(tester, 'Recevoir le lien');
      expect(find.text('Mot de passe incorrect.'), findsOneWidget);
      await tester.enterText(fields.at(1), 'right');
      await tap(tester, 'Recevoir le lien');
      expect(api.sent, {
        'email': 'ada@example.org',
        'current_password': 'right',
      });
      expect(find.textContaining('un message vient de partir'), findsOneWidget);
    });

    testWidgets('an address is confirmed by its account', (tester) async {
      await start(tester, link: const EmailLink(LinkKind.verifyEmail, 'good'));
      expect(
        find.textContaining('pour confirmer votre adresse'),
        findsOneWidget,
      );
      await signIn(tester, 'right');
      expect(france, findsNothing);
      await tap(tester, 'Relier cette adresse à mon compte');
      expect(api.sent, {'token': 'good'});
      await tap(tester, 'Continuer');
      expect(france, findsOneWidget);
    });
  });

  group('with a second factor', () {
    Future<void> tap(WidgetTester tester, String label) async {
      await tester.ensureVisible(find.text(label));
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }

    testWidgets('asks for a code after the password', (tester) async {
      api.hasSecondFactor = true;
      await start(tester);
      await signIn(tester, 'right');
      expect(find.byType(CodeScreen), findsOneWidget);
      expect(france, findsNothing);
      await tester.enterText(find.byType(EditableText), '000000');
      await tap(tester, 'Se connecter');
      expect(find.textContaining('Ce code est faux'), findsOneWidget);
      await tester.enterText(find.byType(EditableText), '123456');
      await tap(tester, 'Se connecter');
      expect(france, findsOneWidget);
      expect(store.token, 'refresh');
    });

    testWidgets('a sign-in can be given up', (tester) async {
      api.hasSecondFactor = true;
      await start(tester);
      await signIn(tester, 'right');
      await tap(tester, 'Annuler');
      expect(find.byType(LoginScreen), findsOneWidget);
    });

    testWidgets('is activated, then removed', (tester) async {
      await start(tester);
      await signIn(tester, 'right');
      await tester.tap(find.bySemanticsLabel('Double authentification'));
      await tester.pumpAndSettle();
      await tap(tester, 'Activer');
      expect(find.byType(QrPicture), findsOneWidget);
      expect(find.textContaining('JBSW Y3DP'), findsOneWidget);
      final fields = find.descendant(
        of: find.byType(SecondFactorForm),
        matching: find.byWidgetPredicate(
          (widget) => widget is EditableText && !widget.readOnly,
        ),
      );
      await tester.enterText(fields.at(0), '123456');
      await tester.enterText(fields.at(1), 'wrong');
      await tap(tester, 'Activer');
      expect(find.text('Mot de passe incorrect.'), findsOneWidget);
      await tester.enterText(fields.at(1), 'right');
      await tap(tester, 'Activer');
      expect(api.sent, {
        'secret': 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP',
        'code': '123456',
        'current_password': 'right',
      });
      expect(find.textContaining('11112222'), findsOneWidget);
      await tap(tester, "J'ai gardé mes codes");
      expect(find.textContaining('11112222'), findsNothing);
      expect(find.textContaining('10 codes de secours'), findsOneWidget);

      await tap(tester, 'Désactiver la double authentification');
      await tester.enterText(fields.at(0), '123456');
      await tap(tester, 'Désactiver');
      expect(api.hasSecondFactor, isFalse);
      expect(find.text('Activer'), findsOneWidget);
    });
  });

  group('with a provider', () {
    String? kept;
    Uri? opened;
    ProviderSignIn browser(ApiSession session) => ProviderSignIn(
      session: session,
      read: () async => kept,
      write: (value) async => kept = value,
      open: (page) async => opened = page,
    );
    setUp(() => kept = opened = null);

    /// Leaves for the page of Google. The state that it will send back.
    Future<String> leave(WidgetTester tester) async {
      await start(tester, browser: browser);
      await tester.tap(find.text('Continuer avec Google'));
      await tester.pumpAndSettle();
      expect(opened, Uri.parse('https://id.example/page'));
      final state = (api.sent! as Map<String, Object?>)['state']! as String;
      await tester.pumpWidget(const SizedBox());
      return state;
    }

    Uri back(Map<String, String> query) =>
        Uri.http('localhost:8090', '/', query);

    testWidgets('only a browser offers it', (tester) async {
      await start(tester);
      expect(find.text('Continuer avec Google'), findsNothing);
    });

    testWidgets('the map opens on the way back', (tester) async {
      final state = await leave(tester);
      final verifier = (jsonDecode(kept!) as Map<String, Object?>)['verifier'];
      await start(
        tester,
        browser: browser,
        address: back({'state': state, 'code': 'good'}),
      );
      expect(france, findsOneWidget);
      expect(api.sent, containsPair('code_verifier', verifier));
      expect(kept, isNull);
    });

    testWidgets('says why it failed', (tester) async {
      final state = await leave(tester);
      await start(
        tester,
        browser: browser,
        address: back({'state': state, 'code': 'unknown'}),
      );
      expect(find.textContaining("Aucun compte n'est relié"), findsOneWidget);
    });

    testWidgets('the user can give up', (tester) async {
      final state = await leave(tester);
      await start(
        tester,
        browser: browser,
        address: back({'state': state, 'error': 'access_denied'}),
      );
      expect(find.text("La connexion n'a pas abouti."), findsOneWidget);
    });

    testWidgets('a link made by someone else does nothing', (tester) async {
      await leave(tester);
      api.routes.clear();
      await start(
        tester,
        browser: browser,
        address: back({'state': 'forged', 'code': 'good'}),
      );
      expect(find.text('Connexion'), findsOneWidget);
      expect(api.routes, isNot(contains('/v1/auth/providers/google/login')));
    });

    test('the address given to the provider has no query', () async {
      final session = ApiSession(
        ApiClient(
          Uri.parse('http://localhost'),
          httpClient: MockClient(api.answer),
        ),
      );
      final provider = (await session.options()).providers.single;
      final page = Uri.parse('http://localhost:8090/?code=old#/');
      await browser(session).leaveFor(provider, page);
      expect(api.sent, containsPair('redirect_uri', 'http://localhost:8090/'));
    });

    test('the view comes back with the user', () async {
      final session = ApiSession(
        ApiClient(
          Uri.parse('http://localhost'),
          httpClient: MockClient(api.answer),
        ),
      );
      final provider = (await session.options()).providers.single;
      const view = '/map?day=1914-08-01';
      await browser(session)
          .leaveFor(provider, Uri.parse('http://localhost:8090/#$view'));
      final state = (jsonDecode(kept!) as Map<String, Object?>)['state'];
      final back = browser(session);
      await back.comeBack(Uri.http('localhost:8090', '/', {'state': state}));
      expect(back.view, Uri.parse(view));
    });
  });

  testWidgets('the session of the last time opens the map', (tester) async {
    api.open = true;
    store.token = 'kept';
    await start(tester);
    expect(france, findsOneWidget);
    expect(api.routes.first, '/v1/auth/refresh');
  });

  group('the view of the address', () {
    const view = '/map?day=1980-01-01&borders=demo&color=indicator:population';

    testWidgets('opens after signing in, and not after signing out', (
      tester,
    ) async {
      await start(tester, view: view);
      expect(find.byType(LoginScreen), findsOneWidget);
      expect(world.address.toString(), view);
      await signIn(tester, 'right');
      expect(world.day, DateTime.utc(1980));
      expect(world.address.toString(), view);

      world.showFront();
      await tester.pumpAndSettle();
      await tester.tap(find.bySemanticsLabel('Se déconnecter'));
      await tester.pumpAndSettle();
      expect(world.address.toString(), '/');
    });

    testWidgets('comes back when the session has expired', (tester) async {
      await start(tester, view: view);
      await signIn(tester, 'right');
      api.open = false;
      world.goTo(DateTime.utc(2020));
      await tester.pumpAndSettle();
      expect(find.byType(LoginScreen), findsOneWidget);
      await signIn(tester, 'right');
      expect(world.address.toString(), view.replaceFirst('1980', '2020'));
    });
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
