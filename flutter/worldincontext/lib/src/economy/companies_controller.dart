import '../api.dart';
import '../loaded.dart';

/// The companies of a day, or the institutions.
class CompaniesController extends LoadingController {
  CompaniesController(
    this._api,
    this._day, {
    required this.kind,
    required this.perspective,
  }) {
    _load();
  }

  final WorldApi _api;

  DateTime _day;
  DateTime get day => _day;

  final OrganizationKind kind;

  /// The key of the one that draws the outline of the territory.
  final String perspective;

  /// Where to look. Null for the whole world.
  Territory? _territory;
  Territory? get territory => _territory;

  final companies = Loaded<Companies>();

  CompanyPoint? _open;
  CompanyPoint? get open => _open;

  /// Its whole history: it does not depend on the day.
  final facts = Loaded<List<CompanyFact>>();

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    _load();
  }

  void lookIn(Territory? territory) {
    _territory = territory;
    _load();
    close();
  }

  void openCompany(CompanyPoint company) {
    _open = company;
    load(
      facts,
      (request) => _api.company(company.id, kind: kind, cancellation: request),
    );
    notify();
  }

  void close() {
    facts.clear();
    _open = null;
    notify();
  }

  void _load() => load(
    companies,
    (request) => _api.companies(
      kind: kind,
      day: _day,
      perspective: perspective,
      territoryId: _territory?.id,
      cancellation: request,
    ),
  );
}
