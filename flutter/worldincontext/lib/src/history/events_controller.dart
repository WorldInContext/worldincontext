import '../api.dart';
import '../loaded.dart';

/// What was happening on a day. Nothing is asked to the API until it is shown.
class EventsController extends LoadingController {
  EventsController(this._api, this._day);

  final WorldApi _api;

  DateTime _day;
  DateTime get day => _day;

  /// The categories that are shown. The answer has all of them.
  final _kinds = <String>{};
  bool get shown => _kinds.isNotEmpty;

  final events = Loaded<Events>();

  /// Where the fighting was around the day.
  final zones = Loaded<ConflictZones>();

  /// The place whose events are listed. Null for all of them.
  EventPlace? _place;
  EventPlace? get place => _place;

  void show(String kind) {
    final first = _kinds.isEmpty;
    _kinds.add(kind);
    if (first) _load();
    notify();
  }

  void hide(String kind) {
    _kinds.remove(kind);
    _place = null;
    if (_kinds.isEmpty) cancelAll();
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    // Nothing says that something was happening there on another day.
    _place = null;
    if (shown) _load();
  }

  /// Keeps only the events of [place], or shows them all again.
  void lookIn(EventPlace? place) {
    _place = place;
    notify();
  }

  @override
  void clear() {
    _kinds.clear();
    _place = null;
    super.clear();
  }

  void _load() {
    load(events, (request) => _api.events(day: _day, cancellation: request));
    load(
      zones,
      (request) => _api.conflictZones(day: _day, cancellation: request),
    );
  }
}
