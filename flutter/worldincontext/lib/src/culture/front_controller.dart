import '../api.dart';
import '../languages.dart';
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

  final front = Loaded<Front>();

  /// What was happening in the world that day.
  final events = Loaded<Events>();

  /// The figures of the country of the main ballot. The page does without them if they fail.
  final profile = Loaded<Profile>();

  void show() {
    if (_shown) return;
    _shown = true;
    _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    cancelAll();
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_shown) _load();
  }

  @override
  void translate() => askAgain(profile);

  @override
  void clear() {
    _shown = false;
    super.clear();
  }

  void _load() {
    profile.clear();
    load(
      front,
      (request) => _api.politics.front(day: _day, cancellation: request),
      then: () {
        if (front.value?.lead case final lead?) {
          load(
            profile,
            (request) => _api.profile(
              lead.territoryId,
              day: _day,
              language: language.code,
              cancellation: request,
            ),
          );
        }
      },
    );
    load(events, (request) => _api.events(day: _day, cancellation: request));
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
