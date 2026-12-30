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

  final places = Loaded<WorkPlaces>();

  WorkPlace? _open;
  WorkPlace? get open => _open;

  final works = Loaded<PlaceWorks>();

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
    works.clear();
    _open = null;
    notify();
  }

  void _load() {
    load(
      places,
      (request) => _api.workPlaces(
        day: _day,
        nature: nature,
        search: _search,
        cancellation: request,
      ),
    );
    if (_open != null) _loadWorks();
  }

  void _loadWorks() => load(
    works,
    (request) => _api.worksOf(
      _open!.id,
      day: _day,
      nature: nature,
      search: _search,
      cancellation: request,
    ),
  );
}
