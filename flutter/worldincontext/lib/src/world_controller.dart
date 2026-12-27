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
  WorldController(this._api, {DateTime? today}) : today = today ?? _today();

  final WorldApi _api;

  static DateTime _today() {
    final now = DateTime.now();
    return DateTime.utc(now.year, now.month, now.day);
  }

  final DateTime today;

  /// Null until the user or the timeline chose one.
  DateTime? _day;
  DateTime get day => _day ?? today;

  Timeline? _timeline;

  /// The days that can be chosen, both included. Null until known, or without any border.
  ({DateTime first, DateTime last})? get period {
    final first = _timeline?.firstDay;
    if (first == null || first.isAfter(today)) return null;
    final last = _timeline!.lastDay;
    return (
      first: first,
      last: last == null || last.isAfter(today) ? today : last,
    );
  }

  /// Years of [period] with a shortcut: some landmarks, and where profiles start and end.
  List<int> get shortcuts {
    final period = this.period;
    if (period == null) return const [];
    final (:first, :last) = period;
    final years = {
      for (final year in landmarks)
        if (year >= first.year) year,
      for (final (:from, :to) in _profilesIn(first, last)) ...[
        from.year,
        to.year,
      ],
      last.year,
    };
    return years.where((year) => year <= last.year).toList()..sort();
  }

  /// The periods of the profiles, both days included, cut to those of the borders.
  Iterable<({DateTime from, DateTime to})> _profilesIn(
    DateTime first,
    DateTime last,
  ) sync* {
    for (final (:from, :to) in _timeline!.profiles) {
      final start = from == null || from.isBefore(first) ? first : from;
      final end = to == null || to.isAfter(last)
          ? last
          : DateTime.utc(to.year, to.month, to.day - 1);
      if (!start.isAfter(end)) yield (from: start, to: end);
    }
  }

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
  Names _openNames = const Names([]);
  Names get openNames => _profile.value?.names ?? _openNames;

  Loaded<Profile> _profile = const Loaded.nothing();
  Loaded<Profile> get profile => _profile;
  Cancellation? _profileRequest;

  /// Who governs [openId] that day. Loaded apart: one can be known without the other.
  Loaded<Government> _government = const Loaded.nothing();
  Loaded<Government> get government => _government;
  Cancellation? _governmentRequest;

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
    _timeline = null;
    _loadTimeline();
    _notify();
  }

  void goTo(DateTime day) {
    if (day == this.day) return;
    _day = day;
    // Otherwise the map follows the timeline.
    if (_timeline != null) _loadMap();
    if (_openId != null) _loadOpened();
    _notify();
  }

  void open(Territory territory) {
    _openId = territory.id;
    _openNames = territory.names;
    _loadOpened();
    _notify();
  }

  void close() {
    _profileRequest?.cancel();
    _governmentRequest?.cancel();
    _openId = null;
    _notify();
  }

  /// Forgets everything but the day, when the user leaves.
  void clear() {
    _mapRequest?.cancel();
    _profileRequest?.cancel();
    _governmentRequest?.cancel();
    _perspectives = const Loaded.nothing();
    _perspective = null;
    _timeline = null;
    _map = const Loaded.nothing();
    _openId = null;
    _openNames = const Names([]);
    _profile = const Loaded.nothing();
    _government = const Loaded.nothing();
    _notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_perspectives.error != null) {
      start();
      return;
    }
    if (_map.error != null) _timeline == null ? _loadTimeline() : _loadMap();
    if (_openId != null && _profile.error != null) _loadProfile();
    if (_openId != null && _government.error != null) _loadGovernment();
    _notify();
  }

  /// Finds the days with data, then loads the map of one of them.
  void _loadTimeline() {
    _mapRequest?.cancel();
    final request = _mapRequest = Cancellation();
    _map = const Loaded.loading();
    _follow(
      request,
      _api.timeline(
        perspective: _perspective!.key,
        domain: domain,
        cancellation: request,
      ),
      (result) {
        final timeline = result.value;
        if (timeline == null) {
          _map = Loaded.failed(result.error!);
          return;
        }
        _timeline = timeline;
        if (period case (:final first, :final last)) {
          final day = _day ?? _timeline!.startDay ?? last;
          _day = day.isBefore(first)
              ? first
              : day.isAfter(last)
              ? last
              : day;
        }
        _loadMap();
      },
    );
  }

  void _loadMap() {
    _mapRequest?.cancel();
    final request = _mapRequest = Cancellation();
    _map = Loaded.loading(_map.value);
    _follow(
      request,
      _api.map(
        day: day,
        perspective: _perspective!.key,
        domain: domain,
        language: language,
        cancellation: request,
      ),
      (result) => _map = result,
    );
  }

  void _loadOpened() {
    _loadProfile();
    _loadGovernment();
  }

  void _loadGovernment() {
    _governmentRequest?.cancel();
    final request = _governmentRequest = Cancellation();
    // Those of another day must not stay under the new one.
    _government = const Loaded.loading();
    _follow(
      request,
      _api.government(_openId!, day: day, cancellation: request),
      (result) => _government = result,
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
        day: day,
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
    _governmentRequest?.cancel();
    super.dispose();
  }
}
