import '../api.dart';
import 'infrastructures_api.dart';
import '../loaded.dart';

/// The infrastructures of a day, of one kind.
class InfrastructuresController extends LoadingController {
  InfrastructuresController(
    this._api,
    this._day, {
    required this.code,
    required this.perspective,
  }) {
    load(
      kinds,
      (request) => _api.kinds(cancellation: request),
      then: () {
        _kind = kinds.value?.where((kind) => kind.code == code).firstOrNull;
        _category = _known(_category);
        if (_kind != null) _load();
      },
    );
  }

  final InfrastructuresApi _api;

  DateTime _day;
  DateTime get day => _day;

  /// Of the kind.
  final String code;

  /// The key of the one that draws the outline of the territory.
  final String perspective;

  final kinds = Loaded<List<InfrastructureKind>>();

  /// Null until the API gave it, or if it is not published.
  InfrastructureKind? _kind;
  InfrastructureKind? get kind => _kind;

  /// Code of the only category to show. Null for all of them.
  String? _category;
  String? get category => _category;

  /// Where to look. Null for the whole world.
  Territory? _territory;
  Territory? get territory => _territory;

  final found = Loaded<Infrastructures>();

  /// Those of the chosen category. The same lists until the choice or the answer changes.
  List<InfrastructurePoint> _points = const [];
  List<InfrastructurePoint> get points => _points;
  List<InfrastructureLines> _lines = const [];
  List<InfrastructureLines> get lines => _lines;

  InfrastructurePoint? _open;
  InfrastructurePoint? get open => _open;

  /// What is counted in the one that is open.
  final traffic = Loaded<List<Traffic>>();

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    _load();
  }

  void chooseCategory(String? code) {
    _category = _known(code);
    _open = null;
    _filter();
    notify();
  }

  /// An address may name one that is gone. Everything is kept until the kind is there.
  String? _known(String? category) =>
      _kind?.categories.containsKey(category) ?? true ? category : null;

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
    traffic.clear();
    notify();
  }

  void _filter() {
    final category = _category;
    bool kept(String code) => category == null || code == category;
    _points = [
      for (final point in found.value?.points ?? const <InfrastructurePoint>[])
        if (kept(point.category)) point,
    ];
    _lines = [
      for (final line in found.value?.lines ?? const <InfrastructureLines>[])
        if (kept(line.category)) line,
    ];
  }

  void _load() {
    final kind = _kind;
    if (kind == null) return;
    load(
      found,
      (request) => _api.of(
        kind.code,
        day: _day,
        perspective: perspective,
        territoryId: _territory?.id,
        cancellation: request,
      ),
      then: () {
        _filter();
        // It may not be there on the new day.
        final id = _open?.id;
        _open = points.where((point) => point.id == id).firstOrNull;
        _loadTraffic();
      },
    );
    _filter();
  }

  void _loadTraffic() {
    final open = _open;
    if (open == null) return traffic.clear();
    load(
      traffic,
      (request) =>
          _api.trafficOf(open.record, day: _day, cancellation: request),
    );
  }
}
