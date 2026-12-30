import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'heritage_api.dart';
import '../loaded.dart';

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

  Loaded<HeritageSites> _sites = const Loaded.nothing();
  Loaded<HeritageSites> get sites => _sites;
  Cancellation? _sitesRequest;

  /// It stays while the sites of another day are loading. Null if it is not known.
  HeritageKind? _described;
  HeritageKind? get kind => _described;

  HeritageSite? _open;
  HeritageSite? get open => _open;

  Loaded<SiteDetail> _detail = const Loaded.nothing();
  Loaded<SiteDetail> get detail => _detail;
  Cancellation? _detailRequest;

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    _load();
  }

  void openSite(HeritageSite site) {
    _open = site;
    _loadDetail();
    notify();
  }

  void close() {
    _detailRequest?.cancel();
    _open = null;
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_sites.error != null) _loadSites();
    if (_open != null && _detail.error != null) _loadDetail();
    notify();
  }

  void _load() {
    _loadSites();
    if (_open != null) _loadDetail();
  }

  void _loadSites() {
    _sitesRequest?.cancel();
    final request = _sitesRequest = Cancellation();
    // The marks of another day must not stay under the new one.
    _sites = const Loaded.loading();
    follow(request, _api.sites(day: _day, kind: _kind, cancellation: request), (
      result,
    ) {
      _sites = result;
      if (result.value case final found?) {
        _described = found.kinds
            .where((kind) => kind.code == _kind)
            .firstOrNull;
      }
    });
  }

  void _loadDetail() {
    _detailRequest?.cancel();
    final request = _detailRequest = Cancellation();
    _detail = const Loaded.loading();
    follow(
      request,
      _api.site(_open!.id, day: _day, cancellation: request),
      (result) => _detail = result,
    );
  }

  @override
  void dispose() {
    _sitesRequest?.cancel();
    _detailRequest?.cancel();
    super.dispose();
  }
}
