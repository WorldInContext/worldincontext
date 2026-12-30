import 'dart:async';
import 'dart:convert';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:test/test.dart';

/// An API with one account, whose refresh tokens work once.
class FakeServer {
  bool open = false;
  int life = 900;
  int _count = 0;
  String? access, refresh;
  final calls = <String>[];

  /// Makes `refresh` fail like a network that is down.
  bool offline = false;

  Future<http.Response> answer(http.Request request) async {
    await Future<void>.delayed(const Duration(milliseconds: 5));
    final route = request.url.pathSegments.last;
    calls.add(route);
    if (route == 'books') {
      final sent = request.headers['Authorization'];
      return open || (access != null && sent == 'Bearer $access')
          ? _json(200, {'title': 'Atlas'})
          : _error(401, 'unauthenticated');
    }
    if (open) return http.Response('', 404);
    final body = jsonDecode(request.body) as Map<String, Object?>;
    switch (route) {
      case 'login':
        if (body['password'] != 'right' &&
            body['second_factor_token'] != 'token') {
          return _error(401, 'invalid_credentials');
        }
        if (body['username'] == 'eve') {
          return _json(202, {'second_factor_token': 'token', 'expires_in': 60});
        }
        // A sign-in that waits for a code ends here too.
        if (body['code'] == 'wrong') return _error(422, 'wrong_code');
        return _tokens();
      case 'refresh':
        if (offline) throw http.ClientException('offline');
        if (body['refresh_token'] != refresh) {
          access = refresh = null;
          return _error(401, 'invalid_refresh_token');
        }
        return _tokens();
      default:
        if (body['refresh_token'] == refresh) access = refresh = null;
        return http.Response('', 204);
    }
  }

  http.Response _tokens() {
    _count++;
    access = 'a$_count';
    refresh = 'r$_count';
    return _json(200, {
      'token_type': 'Bearer',
      'access_token': access,
      'expires_in': life,
      'refresh_token': refresh,
      'refresh_expires_in': 2592000,
    });
  }

  static http.Response _json(int status, Object body) =>
      http.Response(jsonEncode(body), status);

  static http.Response _error(int status, String code) => _json(status, {
    'error': {'code': code, 'message': ''},
  });
}

class BrokenStore implements TokenStore {
  @override
  Future<String?> read() => throw StateError('no keyring');

  @override
  Future<void> write(String? token) => throw StateError('no keyring');
}

void main() {
  late FakeServer server;
  late MemoryTokenStore store;
  late ApiSession session;
  late ApiClient client;

  void start({TokenStore? tokens}) {
    final url = Uri.parse('http://localhost');
    session = ApiSession(
      ApiClient(url, httpClient: MockClient(server.answer)),
      store: tokens ?? store,
    );
    client = ApiClient(
      url,
      httpClient: MockClient(server.answer),
      session: session,
    );
    addTearDown(session.close);
    addTearDown(client.close);
  }

  setUp(() {
    server = FakeServer();
    store = MemoryTokenStore();
    start();
  });

  Future<String> read() =>
      client.get(['books'], decode: (json) => json['title']! as String);

  Matcher refused(String code) => throwsA(
    isA<ApiErrorResponse>().having((error) => error.code, 'code', code),
  );

  test('an open API needs no user', () async {
    server.open = true;
    expect(await read(), 'Atlas');
    expect(session.status, SessionStatus.anonymous);
  });

  test('says that a user is needed, then sends the token', () async {
    final seen = <SessionStatus>[];
    session.changes.listen(seen.add);
    await expectLater(read(), refused('unauthenticated'));
    await expectLater(
      session.signIn('ada', 'wrong'),
      refused('invalid_credentials'),
    );
    await session.signIn('ada', 'right');
    expect(await read(), 'Atlas');
    expect(store.token, 'r1');
    expect(seen, [SessionStatus.signInNeeded, SessionStatus.signedIn]);
  });

  test('waits for the code of a second factor', () async {
    await session.signIn('eve', 'right');
    expect(session.status, SessionStatus.codeNeeded);
    expect(store.token, isNull);
    await expectLater(session.sendCode('wrong'), refused('wrong_code'));
    expect(session.status, SessionStatus.codeNeeded);
    session.cancelSignIn();
    expect(session.status, SessionStatus.signInNeeded);
    await session.signIn('eve', 'right');
    await session.sendCode('123456');
    expect(session.status, SessionStatus.signedIn);
    expect(await read(), 'Atlas');
  });

  test('requests at the same time share one renewal', () async {
    await session.signIn('ada', 'right');
    server.access = 'ended';
    expect(await Future.wait([read(), read(), read()]), hasLength(3));
    expect(server.calls.where((call) => call == 'refresh'), hasLength(1));
    expect(store.token, 'r2');
  });

  test('renews a token that is about to end, before it is refused', () async {
    server.life = 10;
    await session.signIn('ada', 'right');
    await read();
    expect(server.calls, ['login', 'refresh', 'books']);
  });

  test('takes back the session of the last time', () async {
    await session.signIn('ada', 'right');
    start();
    await session.restore();
    expect(session.status, SessionStatus.signedIn);
    expect(await read(), 'Atlas');
    expect(store.token, 'r2');
  });

  test('a session closed by the server asks to sign in again', () async {
    await session.signIn('ada', 'right');
    server.access = server.refresh = null;
    await expectLater(read(), refused('unauthenticated'));
    expect(session.status, SessionStatus.expired);
    expect(store.token, isNull);
    await expectLater(read(), refused('unauthenticated'));
    expect(session.status, SessionStatus.expired);
  });

  test('a network failure does not sign out', () async {
    await session.signIn('ada', 'right');
    server
      ..access = 'ended'
      ..offline = true;
    await expectLater(read(), throwsA(isA<ApiUnreachable>()));
    expect(session.status, SessionStatus.signedIn);
    server.offline = false;
    expect(await read(), 'Atlas');
  });

  test('signs out on the server, even during a renewal', () async {
    await session.signIn('ada', 'right');
    server.access = 'ended';
    final reading = read().then((_) {}, onError: (_) {});
    await Future<void>.delayed(const Duration(milliseconds: 7));
    await session.signOut();
    await reading;
    expect(session.status, SessionStatus.signInNeeded);
    expect(server.refresh, isNull);
    expect(store.token, isNull);
  });

  test('a stored token is dropped by an API without users', () async {
    store.token = 'old';
    server.open = true;
    await session.restore();
    expect(await read(), 'Atlas');
    expect(session.status, SessionStatus.anonymous);
    expect(store.token, isNull);
  });

  test('works when nothing can be stored', () async {
    start(tokens: BrokenStore());
    await session.restore();
    await session.signIn('ada', 'right');
    expect(await read(), 'Atlas');
    await session.signOut();
    expect(session.status, SessionStatus.signInNeeded);
  });
}
