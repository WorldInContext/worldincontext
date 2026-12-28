import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'loaded.dart';

/// The companies of a day. Nothing is asked to the API until they are shown.
class CompaniesController extends LoadingController {
  CompaniesController(this._api, this._day);

  final WorldApi _api;

  DateTime _day;
  DateTime get day => _day;

  String? _perspective;

  bool _shown = false;
  bool get shown => _shown;

  /// Where to look. Null for the whole world.
  Territory? _territory;
  Territory? get territory => _territory;

  Loaded<Companies> _companies = const Loaded.nothing();
  Loaded<Companies> get companies => _companies;
  Cancellation? _companiesRequest;

  CompanyPoint? _open;
  CompanyPoint? get open => _open;

  /// Its whole history: it does not depend on the day.
  Loaded<List<CompanyFact>> _facts = const Loaded.nothing();
  Loaded<List<CompanyFact>> get facts => _facts;
  Cancellation? _factsRequest;

  /// [perspective] is the key of the one that draws the outline of the territory.
  void toggle(String perspective) {
    _shown = !_shown;
    _perspective = perspective;
    if (_shown) {
      _load();
    } else {
      _companiesRequest?.cancel();
      _factsRequest?.cancel();
    }
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_shown) _load();
  }

  void lookIn(Territory? territory) {
    _territory = territory;
    _factsRequest?.cancel();
    _open = null;
    _load();
    notify();
  }

  void openCompany(CompanyPoint company) {
    _open = company;
    _loadFacts();
    notify();
  }

  void close() {
    _factsRequest?.cancel();
    _open = null;
    notify();
  }

  void clear() {
    _companiesRequest?.cancel();
    _factsRequest?.cancel();
    _shown = false;
    _perspective = null;
    _territory = null;
    _companies = const Loaded.nothing();
    _open = null;
    _facts = const Loaded.nothing();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_companies.error != null) _load();
    if (_open != null && _facts.error != null) _loadFacts();
    notify();
  }

  void _load() {
    _companiesRequest?.cancel();
    final request = _companiesRequest = Cancellation();
    // The marks of another day must not stay under the new one.
    _companies = const Loaded.loading();
    follow(
      request,
      _api.companies(
        day: _day,
        perspective: _perspective!,
        territoryId: _territory?.id,
        cancellation: request,
      ),
      (result) => _companies = result,
    );
    // Its request was cancelled if the companies were hidden before the answer.
    if (_open != null && _facts.value == null) _loadFacts();
  }

  void _loadFacts() {
    _factsRequest?.cancel();
    final request = _factsRequest = Cancellation();
    _facts = const Loaded.loading();
    follow(
      request,
      _api.company(_open!.id, cancellation: request),
      (result) => _facts = result,
    );
  }

  @override
  void dispose() {
    _companiesRequest?.cancel();
    _factsRequest?.cancel();
    super.dispose();
  }
}
