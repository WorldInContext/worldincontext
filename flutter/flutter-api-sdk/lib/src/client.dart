import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'exceptions.dart';

/// Cancels the requests it was given to.
class Cancellation {
  final _completer = Completer<void>();

  bool get isCancelled => _completer.isCompleted;

  void cancel() {
    if (!isCancelled) _completer.complete();
  }
}

/// Reads JSON objects from a REST API. Every failure is an [ApiException].
class ApiClient {
  ApiClient(
    this.baseUrl, {
    http.Client? httpClient,
    this.headers,
    this.timeout = const Duration(seconds: 20),
    this.cacheSize = 64,
  }) : _http = httpClient ?? http.Client();

  /// For example `https://example.org/api`.
  final Uri baseUrl;

  /// Headers added to each request, such as `Authorization`. Asked again every time, so a
  /// token can be renewed there.
  final Future<Map<String, String>> Function()? headers;

  /// The longest time for a whole answer.
  final Duration timeout;

  /// How many answers are kept in memory, to reuse one when the API says it did not change.
  final int cacheSize;

  final http.Client _http;

  /// The most recently used is the last. The headers are part of the key: an answer given to
  /// a user is never shown to another.
  final _cache = <(Uri, String), ({String etag, String body})>{};

  /// Reads the object at [path], a list of segments that this method escapes.
  Future<T> get<T>(
    List<String> path, {
    Map<String, String> query = const {},
    required T Function(Map<String, Object?> json) decode,
    Cancellation? cancellation,
  }) async {
    final body = await _read(_url(path, query), cancellation);
    try {
      return decode(jsonDecode(body) as Map<String, Object?>);
    } on Object catch (error) {
      throw ApiInvalidAnswer(error);
    }
  }

  Uri _url(List<String> path, Map<String, String> query) => baseUrl.replace(
    pathSegments: [...baseUrl.pathSegments.where((s) => s.isNotEmpty), ...path],
    queryParameters: query.isEmpty ? null : query,
  );

  Future<String> _read(Uri url, Cancellation? cancellation) async {
    final stop = Completer<void>();
    void abort() {
      if (!stop.isCompleted) stop.complete();
    }

    final timer = Timer(timeout, abort);
    unawaited(cancellation?._completer.future.then((_) => abort()));
    try {
      final sent = await headers?.call() ?? const <String, String>{};
      final key = (url, jsonEncode(sent));
      final known = _cache[key];
      final request = http.AbortableRequest(
        'GET',
        url,
        abortTrigger: stop.future,
      );
      request.headers.addAll({
        'Accept': 'application/json',
        ...sent,
        'If-None-Match': ?known?.etag,
      });
      final response = await http.Response.fromStream(
        await _http.send(request),
      );
      if (response.statusCode == 304 && known != null) {
        _keep(key, known);
        return known.body;
      }
      final body = utf8.decode(response.bodyBytes, allowMalformed: true);
      if (response.statusCode != 200) throw _error(response.statusCode, body);
      if (response.headers['etag'] case final etag?) {
        _keep(key, (etag: etag, body: body));
      }
      return body;
    } on ApiException {
      rethrow;
    } on Object catch (error) {
      if (cancellation?.isCancelled ?? false) throw const ApiCancelled();
      if (stop.isCompleted) {
        throw ApiUnreachable(TimeoutException('No answer', timeout));
      }
      throw ApiUnreachable(error);
    } finally {
      timer.cancel();
    }
  }

  void _keep((Uri, String) key, ({String etag, String body}) answer) {
    _cache
      ..remove(key)
      ..[key] = answer;
    if (_cache.length > cacheSize) _cache.remove(_cache.keys.first);
  }

  static ApiErrorResponse _error(int status, String body) {
    Object? json;
    try {
      json = jsonDecode(body);
    } on FormatException {
      // For example the page of a proxy.
    }
    return switch (json) {
      {'error': {'code': final String code, 'message': final String message}} =>
        ApiErrorResponse(status: status, code: code, message: message),
      _ => ApiErrorResponse(
        status: status,
        code: 'http_$status',
        message: 'The answer is not an error of this API.',
      ),
    };
  }

  /// Ends the connections. The client cannot be used afterwards.
  void close() => _http.close();
}
