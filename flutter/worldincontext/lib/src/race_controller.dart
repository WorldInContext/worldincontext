import 'dart:async';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'config.dart';
import 'loaded.dart';
import 'race.dart';

/// The countries ranked year after year. Nothing is asked to the API until it is shown.
class RaceController extends LoadingController {
  RaceController(this._api);

  final WorldApi _api;

  /// Between two years.
  static const step = Duration(milliseconds: 650);

  bool _shown = false;
  bool get shown => _shown;

  String? _perspective;
  DateTime? _at;

  /// The day of the map whose countries are ranked. Null until it is known.
  DateTime? get at => _at;

  Indicator? _indicator;

  /// Null when no indicator has a race.
  Indicator? get indicator => _indicator;

  Loaded<Race> _race = const Loaded.nothing();
  Loaded<Race> get race => _race;
  Cancellation? _request;

  int? _year;

  /// Null until a race is known.
  int? get year => _year;

  Timer? _timer;
  bool get playing => _timer != null;

  String? _followedId;

  /// The country whose rank is told. Null too if it has no figure of this indicator.
  Runner? get followed => _race.value?.runner(_followedId);

  void show(Indicator? indicator) {
    if (_shown) return;
    _shown = true;
    if (_indicator == null) {
      _indicator = indicator;
      _race = const Loaded.nothing();
    }
    if (_race.value == null) _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    _stop();
    _request?.cancel();
    notify();
  }

  /// The countries are those of this map.
  void setMap(String perspective, DateTime at) {
    if (perspective == _perspective && at == _at) return;
    _perspective = perspective;
    _at = at;
    _race = const Loaded.nothing();
    _stop();
    if (_shown) _load();
  }

  void choose(Indicator indicator) {
    if (indicator.code == _indicator?.code) return;
    _indicator = indicator;
    _stop();
    // The figures of another indicator must not stay under the new name.
    _race = const Loaded.nothing();
    _load();
    notify();
  }

  void goTo(int year) {
    _stop();
    _year = year;
    notify();
  }

  void followCountry(String? id) {
    _followedId = id;
    notify();
  }

  /// Goes on to the last year, or starts again from the first one when it is there.
  void play() {
    final race = _race.value;
    if (race == null || race.isEmpty || playing) return;
    if (_year! >= race.last) _year = race.first;
    _timer = Timer.periodic(step, (_) {
      _year = _year! + 1;
      if (_year! >= race.last) _stop();
      notify();
    });
    notify();
  }

  void pause() {
    _stop();
    notify();
  }

  void retry() {
    _load();
    notify();
  }

  void clear() {
    _request?.cancel();
    _stop();
    _shown = false;
    _perspective = null;
    _at = null;
    _indicator = null;
    _race = const Loaded.nothing();
    _year = null;
    _followedId = null;
    notify();
  }

  void _load() {
    _request?.cancel();
    final (perspective, at, indicator) = (_perspective, _at, _indicator);
    if (perspective == null || at == null || indicator == null) return;
    final request = _request = Cancellation();
    _race = const Loaded.loading();
    follow(
      request,
      _api.race(
        indicator: indicator.code,
        perspective: perspective,
        day: at,
        language: language,
        cancellation: request,
      ),
      (result) {
        _race = result;
        if (result.value case final race? when !race.isEmpty) {
          _year = (_year ?? race.last).clamp(race.first, race.last);
        }
      },
    );
  }

  void _stop() {
    _timer?.cancel();
    _timer = null;
  }

  @override
  void dispose() {
    _request?.cancel();
    _stop();
    super.dispose();
  }
}
