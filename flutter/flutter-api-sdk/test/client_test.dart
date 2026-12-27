import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:test/test.dart';

void main() {
  late HttpServer server;
  late Future<void> Function(HttpRequest request) answer;
  late List<HttpRequest> requests;

  ApiClient client({
    Future<Map<String, String>> Function()? headers,
    Duration timeout = const Duration(seconds: 5),
    int cacheSize = 64,
  }) {
    final client = ApiClient(
      Uri.parse('http://localhost:${server.port}/base/'),
      headers: headers,
      timeout: timeout,
      cacheSize: cacheSize,
    );
    addTearDown(client.close);
    return client;
  }

  Future<void> json(HttpRequest request, Object body, [int status = 200]) {
    request.response
      ..statusCode = status
      ..headers.contentType = ContentType.json
      ..write(jsonEncode(body));
    return request.response.close();
  }

  setUp(() async {
    server = await HttpServer.bind('localhost', 0);
    requests = [];
    server.listen((request) {
      requests.add(request);
      unawaited(answer(request));
    });
  });
  tearDown(() => server.close(force: true));

  String name(Map<String, Object?> json) => json['name']! as String;

  test('escapes the path and the query, and decodes UTF-8', () async {
    answer = (request) => json(request, {'name': 'Éthiopie'});
    final result = await client().get(
      ['v1', 'a/b'],
      query: {'q': 'é&x'},
      decode: name,
    );
    expect(result, 'Éthiopie');
    expect(requests.single.uri.toString(), '/base/v1/a%2Fb?q=%C3%A9%26x');
  });

  test('gives the error of the API', () async {
    answer = (request) => json(request, {
      'error': {'code': 'profile_unavailable', 'message': 'No.'},
    }, 404);
    await expectLater(
      client().get(['x'], decode: name),
      throwsA(
        isA<ApiErrorResponse>()
            .having((e) => e.status, 'status', 404)
            .having((e) => e.code, 'code', 'profile_unavailable'),
      ),
    );
  });

  test('copes with the error page of a proxy', () async {
    answer = (request) {
      request.response
        ..statusCode = 502
        ..write('<html>');
      return request.response.close();
    };
    await expectLater(
      client().get(['x'], decode: name),
      throwsA(isA<ApiErrorResponse>().having((e) => e.code, 'c', 'http_502')),
    );
  });

  test('reports an answer of another form', () async {
    answer = (request) => json(request, {'title': 1});
    await expectLater(
      client().get(['x'], decode: name),
      throwsA(isA<ApiInvalidAnswer>()),
    );
  });

  test('reports a server that cannot be reached', () async {
    final unused = client();
    await server.close(force: true);
    await expectLater(
      unused.get(['x'], decode: name),
      throwsA(isA<ApiUnreachable>()),
    );
  });

  test('gives up after the timeout, even in the middle of an answer', () async {
    answer = (request) async {
      request.response
        ..contentLength = 100
        ..write('{');
      await request.response.flush();
    };
    await expectLater(
      client(timeout: const Duration(milliseconds: 100))
          .get(['x'], decode: name),
      throwsA(
        isA<ApiUnreachable>().having(
          (e) => e.cause,
          'c',
          isA<TimeoutException>(),
        ),
      ),
    );
  });

  test('can be cancelled', () async {
    final cancellation = Cancellation();
    answer = (request) async => cancellation.cancel();
    await expectLater(
      client().get(['x'], decode: name, cancellation: cancellation),
      throwsA(isA<ApiCancelled>()),
    );
  });

  group('with an ETag', () {
    Future<void> tagged(HttpRequest request) {
      if (request.headers.value('if-none-match') == 'W/"1"') {
        request.response.statusCode = 304;
        return request.response.close();
      }
      request.response.headers.set('etag', 'W/"1"');
      return json(request, {'name': 'France'});
    }

    List<String?> sent() => [
      for (final r in requests) r.headers.value('if-none-match'),
    ];

    test('reuses an answer that did not change', () async {
      answer = tagged;
      final api = client();
      expect(await api.get(['x'], decode: name), 'France');
      expect(await api.get(['x'], decode: name), 'France');
      expect(sent(), [null, 'W/"1"']);
    });

    test('never reuses the answer given to someone else', () async {
      answer = tagged;
      var token = 'a';
      final api = client(headers: () async => {'Authorization': token});
      await api.get(['x'], decode: name);
      token = 'b';
      await api.get(['x'], decode: name);
      expect(sent(), [null, null]);
      expect(requests.last.headers.value('authorization'), 'b');
    });

    test('forgets the least recently used', () async {
      answer = tagged;
      final api = client(cacheSize: 2);
      for (final path in ['x', 'y', 'x', 'z', 'x', 'y']) {
        await api.get([path], decode: name);
      }
      expect(sent(), [null, null, 'W/"1"', null, 'W/"1"', null]);
    });
  });
}
