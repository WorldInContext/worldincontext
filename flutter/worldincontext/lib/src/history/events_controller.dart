import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import '../api.dart';
import '../loaded.dart';

/// What was happening on a day. Nothing is asked to the API until it is shown.
class EventsController extends LoadingController {
  EventsController(this._api, this._day);

  final WorldApi _api;

  DateTime _day;
  DateTime get day => _day;

  bool _shown = false;
  bool get shown => _shown;

  Loaded<Events> _events = const Loaded.nothing();
  Loaded<Events> get events => _events;

  /// Where the fighting was around the day.
  Loaded<ConflictZones> _zones = const Loaded.nothing();
  Loaded<ConflictZones> get zones => _zones;
  Cancellation? _request;

  /// The place whose events are listed. Null for all of them.
  EventPlace? _place;
  EventPlace? get place => _place;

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
    // Nothing says that something was happening there on another day.
    _place = null;
    if (_shown) _load();
  }

  /// Keeps only the events of [place], or shows them all again.
  void lookIn(EventPlace? place) {
    _place = place;
    notify();
  }

  void clear() {
    _request?.cancel();
    _shown = false;
    _place = null;
    _events = const Loaded.nothing();
    _zones = const Loaded.nothing();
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
    // The marks of another day must not stay under the new one.
    _events = const Loaded.loading();
    _zones = const Loaded.loading();
    follow(
      request,
      _api.events(day: _day, cancellation: request),
      (result) => _events = result,
    );
    follow(
      request,
      _api.conflictZones(day: _day, cancellation: request),
      (result) => _zones = result,
    );
  }

  @override
  void dispose() {
    _request?.cancel();
    super.dispose();
  }
}
