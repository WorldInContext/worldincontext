import 'package:flutter/foundation.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

/// An answer of the API: not asked yet, loading, a value or an error. See [LoadingController.load].
class Loaded<T> {
  T? _value;
  ApiException? _error;
  bool _loading = false;
  Cancellation? _request;
  VoidCallback? _askAgain;

  T? get value => _value;
  ApiException? get error => _error;
  bool get loading => _loading;

  void cancel() => _request?.cancel();

  /// Goes back to an answer that was not asked.
  void clear() {
    cancel();
    _value = null;
    _error = null;
    _loading = false;
  }
}

/// What a part of the screen shows, with answers of the API that come later.
abstract class LoadingController extends ChangeNotifier {
  /// What the user typed to find a line of its list. It stays while another day is loading.
  String filter = '';

  /// Every one that was asked.
  final _answers = <Loaded<Object?>>{};

  /// Puts in [answer] what [ask] gives, in place of what was loading there. Then calls [then],
  /// even after an error.
  ///
  /// The value before leaves at once, so that it never stays under a new day or a new name,
  /// unless [keep] is true.
  Future<void> load<T>(
    Loaded<T> answer,
    Future<T> Function(Cancellation request) ask, {
    bool keep = false,
    VoidCallback? then,
  }) async {
    _answers.add(answer);
    answer.cancel();
    final request = answer._request = Cancellation();
    answer
      .._askAgain = (() => load(answer, ask, keep: keep, then: then))
      .._value = keep ? answer._value : null
      .._error = null
      .._loading = true;
    T? value;
    ApiException? error;
    try {
      value = await ask(request);
    } on ApiException catch (failure) {
      error = failure;
    }
    if (request.isCancelled) return;
    answer
      .._value = value
      .._error = error
      .._loading = false;
    then?.call();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    for (final answer in _answers.toList()) {
      if (answer.error != null) answer._askAgain!();
    }
    notify();
  }

  /// Asks again for what has names in the language of the application, after it changed.
  void translate() {}

  /// Asks again for [answer], if it was asked.
  @protected
  void askAgain(Loaded<Object?> answer) {
    if (answer.loading || answer.value != null) answer._askAgain!();
  }

  void cancelAll() {
    for (final answer in _answers) {
      answer.cancel();
    }
  }

  /// Forgets everything, when the user leaves.
  void clear() {
    for (final answer in _answers) {
      answer.clear();
    }
    notify();
  }

  bool _disposed = false;

  void notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    cancelAll();
    super.dispose();
  }
}
