/// Why a request gave no result.
sealed class ApiException implements Exception {
  const ApiException();
}

/// The API answered with an error.
final class ApiErrorResponse extends ApiException {
  const ApiErrorResponse({
    required this.status,
    required this.code,
    required this.message,
  });

  /// HTTP status.
  final int status;

  /// Stable, meant for programs. `http_<status>` if the body is not `{"error": {…}}`.
  final String code;

  /// For developers: do not show it to users.
  final String message;

  @override
  String toString() => 'ApiErrorResponse($status, $code, $message)';
}

/// The API could not be reached, or was too slow.
final class ApiUnreachable extends ApiException {
  const ApiUnreachable(this.cause);

  final Object cause;

  @override
  String toString() => 'ApiUnreachable($cause)';
}

/// The answer does not have the expected form: the client and the API may not match.
final class ApiInvalidAnswer extends ApiException {
  const ApiInvalidAnswer(this.cause);

  final Object cause;

  @override
  String toString() => 'ApiInvalidAnswer($cause)';
}

/// The caller cancelled the request.
final class ApiCancelled extends ApiException {
  const ApiCancelled();

  @override
  String toString() => 'ApiCancelled()';
}
