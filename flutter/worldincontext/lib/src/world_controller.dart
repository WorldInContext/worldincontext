import 'package:flutter/foundation.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'config.dart';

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

/// What the screen shows: a day, the map of that day, and the territory that is open.
class WorldController extends ChangeNotifier {
  WorldController(this._api, {required this._day});

  final WorldApi _api;

  DateTime _day;
  DateTime get day => _day;

  Loaded<List<Perspective>> _perspectives = const Loaded.nothing();
  Loaded<List<Perspective>> get perspectives => _perspectives;

  /// Null until there is only one or the user chose: none is neutral, so none is a default.
  Perspective? _perspective;
  Perspective? get perspective => _perspective;

  Loaded<WorldMap> _map = const Loaded.nothing();
  Loaded<WorldMap> get map => _map;
  Cancellation? _mapRequest;

  String? _openId;
  String? get openId => _openId;

  /// The names it had when it was opened, for the days without a profile.
  List<String> _openNames = const [];
  List<String> get openNames => _profile.value?.names ?? _openNames;

  Loaded<Profile> _profile = const Loaded.nothing();
  Loaded<Profile> get profile => _profile;
  Cancellation? _profileRequest;

  /// Loads the perspectives, then the map. Also used to try again.
  Future<void> start() async {
    _perspectives = const Loaded.loading();
    _notify();
    try {
      final found = await _api.perspectives();
      _perspectives = Loaded.value(found);
      if (found.length == 1) return choosePerspective(found.single);
    } on ApiException catch (error) {
      _perspectives = Loaded.failed(error);
    }
    _notify();
  }

  void choosePerspective(Perspective perspective) {
    _perspective = perspective;
    _loadMap();
    _notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_perspective != null) _loadMap();
    if (_openId != null) _loadProfile();
    _notify();
  }

  void open(Territory territory) {
    _openId = territory.id;
    _openNames = territory.names;
    _loadProfile();
    _notify();
  }

  void close() {
    _profileRequest?.cancel();
    _openId = null;
    _notify();
  }

  /// Forgets everything but the day, when the user leaves.
  void clear() {
    _mapRequest?.cancel();
    _profileRequest?.cancel();
    _perspectives = const Loaded.nothing();
    _perspective = null;
    _map = const Loaded.nothing();
    _openId = null;
    _openNames = const [];
    _profile = const Loaded.nothing();
    _notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_perspectives.error != null) {
      start();
      return;
    }
    if (_map.error != null) _loadMap();
    if (_openId != null && _profile.error != null) _loadProfile();
    _notify();
  }

  void _loadMap() {
    _mapRequest?.cancel();
    final request = _mapRequest = Cancellation();
    _map = Loaded.loading(_map.value);
    _follow(
      request,
      _api.map(
        day: _day,
        perspective: _perspective!.key,
        domain: domain,
        language: language,
        cancellation: request,
      ),
      (result) => _map = result,
    );
  }

  void _loadProfile() {
    _profileRequest?.cancel();
    final request = _profileRequest = Cancellation();
    // The figures of another day must not stay under the new one.
    _profile = const Loaded.loading();
    _follow(
      request,
      _api.profile(
        _openId!,
        day: _day,
        domain: domain,
        language: language,
        cancellation: request,
      ),
      (result) => _profile = result,
    );
  }

  /// Keeps the result of [answer], unless [request] was cancelled for a newer one.
  Future<void> _follow<T>(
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
    _notify();
  }

  bool _disposed = false;

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _mapRequest?.cancel();
    _profileRequest?.cancel();
    super.dispose();
  }
}
