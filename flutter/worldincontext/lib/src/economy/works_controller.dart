import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import '../api.dart';
import '../loaded.dart';

/// The public works of a day, or the other contracts, or the grants.
class WorksController extends LoadingController {
  WorksController(this._api, this._day, this.nature) {
    _load();
  }

  final WorldApi _api;

  DateTime _day;
  DateTime get day => _day;

  final WorkNature nature;

  /// Words to find in the titles, with commas between alternatives. Empty for all the works.
  String _search = '';
  String get search => _search;

  Loaded<WorkPlaces> _places = const Loaded.nothing();
  Loaded<WorkPlaces> get places => _places;
  Cancellation? _placesRequest;

  WorkPlace? _open;
  WorkPlace? get open => _open;

  Loaded<PlaceWorks> _works = const Loaded.nothing();
  Loaded<PlaceWorks> get works => _works;
  Cancellation? _worksRequest;

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    _load();
  }

  void searchFor(String search) {
    if (search == _search) return;
    _search = search;
    _load();
    notify();
  }

  void openPlace(WorkPlace place) {
    _open = place;
    _loadWorks();
    notify();
  }

  void close() {
    _worksRequest?.cancel();
    _open = null;
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_places.error != null) _loadPlaces();
    if (_open != null && _works.error != null) _loadWorks();
    notify();
  }

  void _load() {
    _loadPlaces();
    if (_open != null) _loadWorks();
  }

  void _loadPlaces() {
    _placesRequest?.cancel();
    final request = _placesRequest = Cancellation();
    // The marks of another day or search must not stay under the new one.
    _places = const Loaded.loading();
    follow(
      request,
      _api.workPlaces(
        day: _day,
        nature: nature,
        search: _search,
        cancellation: request,
      ),
      (result) => _places = result,
    );
  }

  void _loadWorks() {
    _worksRequest?.cancel();
    final request = _worksRequest = Cancellation();
    _works = const Loaded.loading();
    follow(
      request,
      _api.worksOf(
        _open!.id,
        day: _day,
        nature: nature,
        search: _search,
        cancellation: request,
      ),
      (result) => _works = result,
    );
  }

  @override
  void dispose() {
    _placesRequest?.cancel();
    _worksRequest?.cancel();
    super.dispose();
  }
}
