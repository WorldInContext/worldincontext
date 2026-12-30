import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'exceptions.dart';
import 'session.dart';

/// Cancels the requests it was given to.
class Cancellation {
  final _completer = Completer<void>();

  bool get isCancelled => _completer.isCompleted;

  void cancel() {
    if (!isCancelled) _completer.complete();
  }
}

/// Exchanges JSON objects with a REST API. Every failure is an [ApiException].
class ApiClient {
  ApiClient(
    this.baseUrl, {
    http.Client? httpClient,
    this.headers,
    this.session,
    this.timeout = const Duration(seconds: 20),
    this.cacheSize = 64,
  }) : _http = httpClient ?? http.Client();

  /// For example `https://example.org/api`.
  final Uri baseUrl;

  /// Headers added to each request. Asked again every time, so they can change.
  final Future<Map<String, String>> Function()? headers;

  /// Adds the token of the user to each request.
  final ApiSession? session;

  /// The longest time for a whole answer.
  final Duration timeout;

  /// How many answers are kept in memory, to reuse one when the API says it did not change.
  final int cacheSize;

  final http.Client _http;

  /// The most recently used is the last. The headers are part of the key: an answer given to
  /// a user is never shown to another.
  final _cache = <(Uri, String), ({String etag, String body})>{};

  /// Reads the object at [path], a list of segments that this method escapes. [token] replaces
  /// that of [session].
  Future<T> get<T>(
    List<String> path, {
    Map<String, String> query = const {},
    required T Function(Map<String, Object?> json) decode,
    Cancellation? cancellation,
    String? token,
  }) async => _decode(
    await _authorized('GET', _url(path, query), cancellation, null, token),
    decode,
  );

  /// Sends [body] to [path] and reads the object of the answer.
  Future<T> post<T>(
    List<String> path, {
    required Map<String, Object?> body,
    required T Function(Map<String, Object?> json) decode,
    Cancellation? cancellation,
    String? token,
  }) async => _decode(
    await _authorized('POST', _url(path, const {}), cancellation, body, token),
    decode,
  );

  /// Sends [body] to [path], when the answer has no content. [token] replaces that of [session].
  Future<void> send(
    List<String> path, {
    required Map<String, Object?> body,
    Cancellation? cancellation,
    String? token,
  }) => _authorized('POST', _url(path, const {}), cancellation, body, token);

  static T _decode<T>(
    String body,
    T Function(Map<String, Object?> json) decode,
  ) {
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

  /// Sends the request again, once, if the API refused a token that could be renewed.
  Future<String> _authorized(
    String method,
    Uri url,
    Cancellation? cancellation, [
    Map<String, Object?>? content,
    String? given,
  ]) async {
    final session = this.session;
    if (session == null || given != null) {
      return _request(method, url, cancellation, content, given);
    }
    final token = await session.token();
    try {
      return await _request(method, url, cancellation, content, token);
    } on ApiErrorResponse catch (error) {
      if (error.status != 401 || !await session.renew(token)) rethrow;
      return _request(
        method,
        url,
        cancellation,
        content,
        await session.token(),
      );
    }
  }

  Future<String> _request(
    String method,
    Uri url,
    Cancellation? cancellation,
    Map<String, Object?>? content,
    String? token,
  ) async {
    final stop = Completer<void>();
    void abort() {
      if (!stop.isCompleted) stop.complete();
    }

    final timer = Timer(timeout, abort);
    unawaited(cancellation?._completer.future.then((_) => abort()));
    try {
      final sent = {
        ...?await headers?.call(),
        if (token != null) 'Authorization': 'Bearer $token',
      };
      final key = (url, jsonEncode(sent));
      final known = method == 'GET' ? _cache[key] : null;
      final request = http.AbortableRequest(
        method,
        url,
        abortTrigger: stop.future,
      );
      request.headers.addAll({
        'Accept': 'application/json',
        ...sent,
        'If-None-Match': ?known?.etag,
      });
      if (content != null) {
        request
          ..headers['Content-Type'] = 'application/json'
          ..body = jsonEncode(content);
      }
      final response = await http.Response.fromStream(
        await _http.send(request),
      );
      if (response.statusCode == 304 && known != null) {
        _keep(key, known);
        return known.body;
      }
      final body = utf8.decode(response.bodyBytes, allowMalformed: true);
      if (response.statusCode < 200 || response.statusCode > 299) {
        throw _error(response, body);
      }
      if (response.headers['etag'] case final etag? when method == 'GET') {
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

  static ApiErrorResponse _error(http.Response response, String body) {
    final status = response.statusCode;
    final seconds = int.tryParse(response.headers['retry-after'] ?? '');
    final retryAfter = seconds == null ? null : Duration(seconds: seconds);
    Object? json;
    try {
      json = jsonDecode(body);
    } on FormatException {
      // For example the page of a proxy.
    }
    return switch (json) {
      {'error': {'code': final String code, 'message': final String message}} =>
        ApiErrorResponse(
          status: status,
          code: code,
          message: message,
          retryAfter: retryAfter,
        ),
      _ => ApiErrorResponse(
        status: status,
        code: 'http_$status',
        message: 'The answer is not an error of this API.',
        retryAfter: retryAfter,
      ),
    };
  }

  /// Ends the connections. The client cannot be used afterwards.
  void close() => _http.close();
}
