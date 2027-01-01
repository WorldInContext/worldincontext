import '../api.dart';
import '../loaded.dart';
import 'creations_api.dart';
import 'people_api.dart';

/// The known discoveries or works of a domain.
class CreationsController extends LoadingController {
  CreationsController(
    this._api,
    this.lives,
    this._day, {
    required this.domain,
    required this.perspective,
  }) {
    _load();
  }

  final CreationsApi _api;

  /// Tells the life of the authors.
  final PeopleApi lives;

  DateTime _day;
  DateTime get day => _day;

  /// The code of the domain.
  final String domain;

  /// The key of the one that draws the outline of the territory.
  final String perspective;

  /// Where to look. Null for the whole world.
  Territory? _territory;
  Territory? get territory => _territory;

  Made _made = Made.past;
  Made get made => _made;

  final creations = Loaded<KnownCreations>();

  Creation? _open;
  Creation? get open => _open;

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

  /// [Made.past] without a choice.
  void choose(Made? chosen) {
    final made = chosen ?? Made.past;
    if (made == _made) return;
    _made = made;
    _load();
    notify();
  }

  void openCreation(Creation creation) {
    _open = creation;
    notify();
  }

  void close() {
    _open = null;
    notify();
  }

  void _load() => load(
    creations,
    (request) => _api.creations(
      day: _day,
      domain: domain,
      perspective: perspective,
      made: _made,
      territoryId: _territory?.id,
      cancellation: request,
    ),
  );
}
