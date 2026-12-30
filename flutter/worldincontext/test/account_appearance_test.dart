import 'dart:convert';
import 'dart:io';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:worldincontext/src/account_appearance.dart';

/// The API, with the appearance kept by the account.
class FakeApi {
  Map<String, Object?>? appearance;
  bool isDown = false;
  int saves = 0;

  Future<http.Response> answer(http.Request request) async {
    final route = request.url.path;
    if (route != '/v1/auth/preferences') {
      return http.Response(
        File('test/fixtures/tokens.json').readAsStringSync(),
        200,
      );
    }
    if (request.headers['Authorization'] != 'Bearer access') {
      return http.Response('', 401);
    }
    // Long enough to change something before the answer.
    await Future<void>.delayed(const Duration(milliseconds: 100));
    if (isDown) return http.Response('', 503);
    if (request.method == 'GET') {
      return http.Response(jsonEncode({'appearance': appearance}), 200);
    }
    final body = jsonDecode(request.body) as Map<String, Object?>;
    appearance = body['appearance']! as Map<String, Object?>;
    saves++;
    return http.Response('', 204);
  }
}

void main() {
  late FakeApi api;
  late ApiSession session;
  late ThemeController themes;

  /// A device where [settings] were chosen before.
  void start([ThemeSettings settings = const ThemeSettings()]) {
    api = FakeApi();
    session = ApiSession(
      ApiClient(
        Uri.parse('http://localhost'),
        httpClient: MockClient(api.answer),
      ),
    );
    themes = ThemeController(themes: WorkspaceThemes.all, settings: settings);
    final appearance = AccountAppearance(session, themes);
    addTearDown(appearance.dispose);
    addTearDown(session.close);
  }

  Future<void> wait(WidgetTester tester) =>
      tester.pump(const Duration(seconds: 1));

  Future<void> signIn(WidgetTester tester) async {
    await session.signIn('ada', 'right');
    await wait(tester);
  }

  const sepia = ThemeSettings(themeId: 'sepia', mode: ThemeMode.dark);

  testWidgets('without an account, nothing is sent', (tester) async {
    start();
    themes.select('sepia');
    await wait(tester);
    expect(api.saves, 0);
  });

  testWidgets('the account replaces the choice of the device', (tester) async {
    start(const ThemeSettings(themeId: 'aurora'));
    api.appearance = sepia.toJson();
    await signIn(tester);
    expect(themes.settings.toJson(), sepia.toJson());
    expect(api.saves, 0);
  });

  testWidgets('a new account takes the choice of the device', (tester) async {
    start(sepia);
    await signIn(tester);
    await wait(tester);
    expect(api.appearance, sepia.toJson());
  });

  testWidgets('the default appearance is not a choice', (tester) async {
    start();
    await signIn(tester);
    await wait(tester);
    expect(api.saves, 0);
  });

  testWidgets('only the last of many changes is sent', (tester) async {
    start();
    await signIn(tester);
    for (final radius in [1.0, 2.0, 3.0]) {
      themes.customize(radius: radius);
      await tester.pump(const Duration(milliseconds: 50));
    }
    await wait(tester);
    expect((api.saves, api.appearance!['radius']), (1, 3));
  });

  testWidgets('a change made while signing in is kept', (tester) async {
    start();
    api.appearance = sepia.toJson();
    await session.signIn('ada', 'right');
    themes.select('mono');
    await wait(tester);
    await wait(tester);
    expect(themes.theme.id, 'mono');
    expect(api.appearance!['theme'], 'mono');
  });

  testWidgets('nothing is sent after signing out', (tester) async {
    start();
    await signIn(tester);
    themes.select('sepia');
    await session.signOut();
    await wait(tester);
    expect(api.saves, 0);
    expect(themes.theme.id, 'sepia');
  });

  testWidgets('works when the server fails', (tester) async {
    start(sepia);
    api.isDown = true;
    await signIn(tester);
    themes.select('mono');
    await wait(tester);
    expect(themes.theme.id, 'mono');
    api.isDown = false;
    themes.setMode(ThemeMode.light);
    await wait(tester);
    expect(api.appearance, themes.settings.toJson());
  });
}
