import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'heritage_api.dart';
import '../loaded.dart';

/// The heritage of a day. Nothing is asked to the API until it is shown.
class HeritageController extends LoadingController {
  HeritageController(this._api, this._day);

  final HeritageApi _api;

  DateTime _day;
  DateTime get day => _day;

  bool _shown = false;
  bool get shown => _shown;

  /// Null until the user chose: the API then gives the first one.
  String? _kind;

  Loaded<HeritageSites> _sites = const Loaded.nothing();
  Loaded<HeritageSites> get sites => _sites;
  Cancellation? _sitesRequest;

  /// The kinds stay while the sites of another one are loading.
  List<HeritageKind> _kinds = const [];
  List<HeritageKind> get kinds => _kinds;

  /// The kind that is shown, or is loading. Null if none is known.
  HeritageKind? get kind {
    final code = _kind ?? _sites.value?.kind;
    return _kinds.where((kind) => kind.code == code).firstOrNull ??
        _kinds.firstOrNull;
  }

  HeritageSite? _open;
  HeritageSite? get open => _open;

  Loaded<SiteDetail> _detail = const Loaded.nothing();
  Loaded<SiteDetail> get detail => _detail;
  Cancellation? _detailRequest;

  void show() {
    if (_shown) return;
    _shown = true;
    _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    _sitesRequest?.cancel();
    _detailRequest?.cancel();
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_shown) _load();
  }

  void choose(HeritageKind kind) {
    if (kind.code == this.kind?.code) return;
    _kind = kind.code;
    _detailRequest?.cancel();
    _open = null;
    _load();
    notify();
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

  void clear() {
    _sitesRequest?.cancel();
    _detailRequest?.cancel();
    _shown = false;
    _kind = null;
    _kinds = const [];
    _sites = const Loaded.nothing();
    _open = null;
    _detail = const Loaded.nothing();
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
      if (result.value case final found?) _kinds = found.kinds;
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
