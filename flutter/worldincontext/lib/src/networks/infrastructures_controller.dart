import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import '../api.dart';
import 'infrastructures_api.dart';
import '../loaded.dart';

/// The infrastructures of a day, one kind at a time. Nothing is asked to the API until they are
/// shown.
class InfrastructuresController extends LoadingController {
  InfrastructuresController(this._api, this._day);

  final InfrastructuresApi _api;

  DateTime _day;
  DateTime get day => _day;

  /// The key of the one that draws the outline of the territory.
  String _perspective = '';

  bool _shown = false;
  bool get shown => _shown;

  Loaded<List<InfrastructureKind>> _kinds = const Loaded.nothing();
  Loaded<List<InfrastructureKind>> get kinds => _kinds;
  Cancellation? _kindsRequest;

  /// Null until the API gave them.
  InfrastructureKind? _kind;
  InfrastructureKind? get kind => _kind;

  /// Code of the only category to show. Null for all of them.
  String? _category;
  String? get category => _category;

  /// Where to look. Null for the whole world.
  Territory? _territory;
  Territory? get territory => _territory;

  Loaded<Infrastructures> _found = const Loaded.nothing();
  Loaded<Infrastructures> get found => _found;
  Cancellation? _request;

  /// Those of the chosen category. The same lists until the choice or the answer changes.
  List<InfrastructurePoint> _points = const [];
  List<InfrastructurePoint> get points => _points;
  List<InfrastructureLines> _lines = const [];
  List<InfrastructureLines> get lines => _lines;

  InfrastructurePoint? _open;
  InfrastructurePoint? get open => _open;

  /// What is counted in the one that is open.
  Loaded<List<Traffic>> _traffic = const Loaded.nothing();
  Loaded<List<Traffic>> get traffic => _traffic;
  Cancellation? _trafficRequest;

  void show(String perspective) {
    _shown = true;
    _perspective = perspective;
    _kinds.value == null ? _loadKinds() : _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    _kindsRequest?.cancel();
    _request?.cancel();
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_shown) _load();
  }

  void choose(InfrastructureKind kind) {
    if (kind == _kind) return;
    _kind = kind;
    _category = null;
    _open = null;
    _load();
    notify();
  }

  void chooseCategory(String? code) {
    _category = code;
    _open = null;
    _filter();
    notify();
  }

  void lookIn(Territory? territory) {
    _territory = territory;
    _open = null;
    _load();
    notify();
  }

  void openPoint(InfrastructurePoint point) {
    _open = point;
    _loadTraffic();
    notify();
  }

  void close() {
    _open = null;
    _loadTraffic();
    notify();
  }

  void clear() {
    _kindsRequest?.cancel();
    _request?.cancel();
    _shown = false;
    _kinds = const Loaded.nothing();
    _kind = null;
    _category = null;
    _territory = null;
    _found = const Loaded.nothing();
    _open = null;
    _loadTraffic();
    _filter();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_kinds.error != null) _loadKinds();
    if (_found.error != null) _load();
    if (_traffic.error != null) _loadTraffic();
    notify();
  }

  void _filter() {
    final category = _category;
    bool kept(String code) => category == null || code == category;
    _points = [
      for (final point in _found.value?.points ?? const <InfrastructurePoint>[])
        if (kept(point.category)) point,
    ];
    _lines = [
      for (final line in _found.value?.lines ?? const <InfrastructureLines>[])
        if (kept(line.category)) line,
    ];
  }

  void _loadKinds() {
    _kindsRequest?.cancel();
    final request = _kindsRequest = Cancellation();
    _kinds = const Loaded.loading();
    follow(request, _api.kinds(cancellation: request), (result) {
      _kinds = result;
      _kind = result.value?.firstOrNull;
      if (_kind != null) _load();
    });
  }

  void _load() {
    final kind = _kind;
    if (kind == null) return;
    _request?.cancel();
    final request = _request = Cancellation();
    // What was there on another day must not stay under the new one.
    _found = const Loaded.loading();
    _filter();
    follow(
      request,
      _api.of(
        kind.code,
        day: _day,
        perspective: _perspective,
        territoryId: _territory?.id,
        cancellation: request,
      ),
      (result) {
        _found = result;
        _filter();
        // It may not be there on the new day.
        final id = _open?.id;
        _open = points.where((point) => point.id == id).firstOrNull;
        _loadTraffic();
      },
    );
  }

  void _loadTraffic() {
    _trafficRequest?.cancel();
    final open = _open;
    if (open == null) {
      _traffic = const Loaded.nothing();
      return;
    }
    final request = _trafficRequest = Cancellation();
    _traffic = const Loaded.loading();
    follow(
      request,
      _api.trafficOf(open.record, day: _day, cancellation: request),
      (result) => _traffic = result,
    );
  }

  @override
  void dispose() {
    _trafficRequest?.cancel();
    _kindsRequest?.cancel();
    _request?.cancel();
    super.dispose();
  }
}
