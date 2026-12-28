import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'config.dart';
import 'loaded.dart';
import 'works_controller.dart';

/// What the screen shows: a day, the map of that day, and the territory that is open.
class WorldController extends LoadingController {
  WorldController(this._api, {DateTime? today}) : today = today ?? _today() {
    works.addListener(notify);
  }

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

  /// The public works, on the same day.
  late final works = WorksController(_api, day);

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

  /// The territories entered one after the other, to see what they are divided into.
  final _entered = <({String id, Names names, Division division})>[];

  /// The one whose divisions are on the map. Null for the whole map.
  ({String id, Names names, Division division})? get inside =>
      _entered.lastOrNull;

  Loaded<WorldMap> _map = const Loaded.nothing();
  Loaded<WorldMap> get map => _map;
  Cancellation? _mapRequest;

  String? _openId;
  String? get openId => _openId;

  /// The names it had when it was opened, for the days without a profile.
  Names _openNames = const Names([]);
  Names get openNames => _profile.value?.names ?? _openNames;

  /// What the territory that is open is divided into, on this day.
  List<Division> get openDivisions =>
      _map.value?.territories
          .where((territory) => territory.id == _openId)
          .firstOrNull
          ?.divisions ??
      const [];

  Loaded<Profile> _profile = const Loaded.nothing();
  Loaded<Profile> get profile => _profile;
  Cancellation? _profileRequest;

  /// Loads the perspectives, then the map. Also used to try again.
  Future<void> start() async {
    _perspectives = const Loaded.loading();
    notify();
    try {
      final found = [
        for (final perspective in await _api.perspectives())
          if (!perspective.byParent) perspective,
      ];
      _perspectives = Loaded.value(found);
      if (found.length == 1) return choosePerspective(found.single);
    } on ApiException catch (error) {
      _perspectives = Loaded.failed(error);
    }
    notify();
  }

  void choosePerspective(Perspective perspective) {
    _perspective = perspective;
    _entered.clear();
    _timeline = null;
    _loadTimeline();
    notify();
  }

  void goTo(DateTime day) {
    if (day == this.day) return;
    works.goTo(_day = day);
    // Otherwise the map follows the timeline.
    if (_timeline != null) _loadMap();
    if (_openId != null) _loadProfile();
    notify();
  }

  void open(Territory territory) {
    _openId = territory.id;
    _openNames = territory.names;
    _loadProfile();
    notify();
  }

  /// Shows a [division] of the territory that is open, instead of the map it is on.
  void enter(Division division) {
    _entered.add((id: _openId!, names: openNames, division: division));
    _changeMap();
  }

  /// Comes back to the map where [inside] was entered.
  void leave() {
    _entered.removeLast();
    _changeMap();
  }

  void _changeMap() {
    close();
    // What was on the other map cannot be opened from this one.
    _map = const Loaded.nothing();
    _loadMap();
    notify();
  }

  void close() {
    _profileRequest?.cancel();
    _openId = null;
    notify();
  }

  /// Forgets everything but the day, when the user leaves.
  void clear() {
    _mapRequest?.cancel();
    _profileRequest?.cancel();
    _perspectives = const Loaded.nothing();
    _perspective = null;
    _entered.clear();
    _timeline = null;
    _map = const Loaded.nothing();
    _openId = null;
    _openNames = const Names([]);
    _profile = const Loaded.nothing();
    works.clear();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_perspectives.error != null) {
      start();
      return;
    }
    if (_map.error != null) _timeline == null ? _loadTimeline() : _loadMap();
    if (_openId != null && _profile.error != null) _loadProfile();
    notify();
  }

  /// Finds the days with data, then loads the map of one of them.
  void _loadTimeline() {
    _mapRequest?.cancel();
    final request = _mapRequest = Cancellation();
    _map = const Loaded.loading();
    follow(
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
          works.goTo(this.day);
        }
        _loadMap();
      },
    );
  }

  void _loadMap() {
    _mapRequest?.cancel();
    final request = _mapRequest = Cancellation();
    _map = Loaded.loading(_map.value);
    follow(
      request,
      _api.map(
        day: day,
        perspective: inside?.division.perspective ?? _perspective!.key,
        within: inside?.id,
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
    follow(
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

  @override
  void dispose() {
    _mapRequest?.cancel();
    _profileRequest?.cancel();
    works.dispose();
    super.dispose();
  }
}
