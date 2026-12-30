import '../loaded.dart';
import 'heritage_api.dart';

/// The heritage of a day, of one kind.
class HeritageController extends LoadingController {
  HeritageController(this._api, this._day, this._kind) {
    _load();
  }

  final HeritageApi _api;

  DateTime _day;
  DateTime get day => _day;

  /// The code of the kind.
  final String _kind;

  final sites = Loaded<HeritageSites>();

  /// It stays while the sites of another day are loading. Null if it is not known.
  HeritageKind? _described;
  HeritageKind? get kind => _described;

  HeritageSite? _open;
  HeritageSite? get open => _open;

  final detail = Loaded<SiteDetail>();

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    _load();
    if (_open != null) _loadDetail();
  }

  void openSite(HeritageSite site) {
    _open = site;
    _loadDetail();
    notify();
  }

  void close() {
    detail.clear();
    _open = null;
    notify();
  }

  void _load() => load(
    sites,
    (request) => _api.sites(day: _day, kind: _kind, cancellation: request),
    then: () {
      if (sites.value case final found?) {
        _described = found.kinds
            .where((kind) => kind.code == _kind)
            .firstOrNull;
      }
    },
  );

  void _loadDetail() => load(
    detail,
    (request) => _api.site(_open!.id, day: _day, cancellation: request),
  );
}
