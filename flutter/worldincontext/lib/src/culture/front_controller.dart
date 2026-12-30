import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import '../api.dart';
import '../config.dart';
import '../loaded.dart';
import '../politics/politics_api.dart';

/// The front page of a day. Nothing is asked to the API until it is shown.
class FrontController extends LoadingController {
  FrontController(this._api, this._day);

  final WorldApi _api;

  DateTime _day;
  DateTime get day => _day;

  bool _shown = false;
  bool get shown => _shown;

  Loaded<Front> _front = const Loaded.nothing();
  Loaded<Front> get front => _front;

  /// What was happening in the world that day.
  Loaded<Events> _events = const Loaded.nothing();
  Loaded<Events> get events => _events;

  /// The figures of the country of the main ballot. The page does without them if they fail.
  Loaded<Profile> _profile = const Loaded.nothing();
  Loaded<Profile> get profile => _profile;

  Cancellation? _request;

  void show() {
    if (_shown) return;
    _shown = true;
    _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    _request?.cancel();
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_shown) _load();
  }

  void clear() {
    _request?.cancel();
    _shown = false;
    _front = const Loaded.nothing();
    _events = const Loaded.nothing();
    _profile = const Loaded.nothing();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    _load();
    notify();
  }

  void _load() {
    _request?.cancel();
    final request = _request = Cancellation();
    // The news of another day must not stay under the new one.
    _front = const Loaded.loading();
    _events = const Loaded.loading();
    _profile = const Loaded.nothing();
    follow(request, _api.politics.front(day: _day, cancellation: request), (
      result,
    ) {
      _front = result;
      if (result.value?.lead case final lead?) {
        follow(
          request,
          _api.profile(
            lead.territoryId,
            day: _day,
            language: language,
            cancellation: request,
          ),
          (result) => _profile = result,
        );
      }
    });
    follow(
      request,
      _api.events(day: _day, cancellation: request),
      (result) => _events = result,
    );
  }

  @override
  void dispose() {
    _request?.cancel();
    super.dispose();
  }
}

/// Whether this event is known to start on [day].
bool startsOn(WorldEvent event, DateTime day) =>
    event.period.from.precision == 'day' && event.period.from.earliest == day;

/// The events of [day] to put on its front page, at most [count]: those that start that day, the
/// longest ones first, then the deadliest, then the most recent.
List<WorldEvent> mainEvents(
  List<WorldEvent> events,
  DateTime day, {
  int count = 5,
}) {
  DateTime start(WorldEvent event) =>
      event.period.from.earliest ?? DateTime.utc(0);
  bool starts(WorldEvent event) => startsOn(event, day);
  final never = DateTime.utc(9999);
  final sorted = [...events]
    ..sort((a, b) {
      if (starts(a) != starts(b)) return starts(a) ? -1 : 1;
      if (starts(a)) {
        final ends = (b.period.to.latest ?? never).compareTo(
          a.period.to.latest ?? never,
        );
        if (ends != 0) return ends;
      }
      final deaths = (b.deaths ?? -1).compareTo(a.deaths ?? -1);
      return deaths != 0 ? deaths : start(b).compareTo(start(a));
    });
  // A great battle has many parts, that would hide the rest of the world.
  final today = sorted.where(starts).take(2);
  return [
    ...today,
    ...sorted.where((event) => !starts(event)).take(count - today.length),
  ];
}
