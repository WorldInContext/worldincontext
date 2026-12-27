import 'package:flutter/foundation.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

/// Something that comes from the API: not asked yet, loading, a value or an error.
@immutable
class Loaded<T> {
  const Loaded.nothing() : value = null, error = null, loading = false;
  const Loaded.loading([this.value]) : error = null, loading = true;
  const Loaded.value(T this.value) : error = null, loading = false;
  const Loaded.failed(ApiException this.error) : value = null, loading = false;

  /// While loading, the previous one if there is one.
  final T? value;

  final ApiException? error;
  final bool loading;
}

/// What a part of the screen shows, with answers of the API that come later.
abstract class LoadingController extends ChangeNotifier {
  /// Keeps the result of [answer], unless [request] was cancelled for a newer one.
  Future<void> follow<T>(
    Cancellation request,
    Future<T> answer,
    void Function(Loaded<T> result) keep,
  ) async {
    Loaded<T> result;
    try {
      result = Loaded.value(await answer);
    } on ApiException catch (error) {
      result = Loaded.failed(error);
    }
    if (request.isCancelled) return;
    keep(result);
    notify();
  }

  bool _disposed = false;

  void notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
