import '../api.dart';
import '../loaded.dart';
import 'people_api.dart';

/// The known people of a domain, on a day or of every time.
class PeopleController extends LoadingController {
  PeopleController(
    this._api,
    this._day, {
    required this.domain,
    required this.perspective,
  }) {
    _load();
  }

  final PeopleApi _api;

  DateTime _day;
  DateTime get day => _day;

  /// The code of the domain.
  final String domain;

  /// The key of the one that draws the outline of the territory.
  final String perspective;

  /// Where to look. Null for the whole world.
  Territory? _territory;
  Territory? get territory => _territory;

  LifePlace _place = LifePlace.life;
  LifePlace get place => _place;

  Lives _lives = Lives.day;
  Lives get lives => _lives;

  final people = Loaded<KnownPeople>();

  Personality? _open;
  Personality? get open => _open;

  /// The whole life: it does not depend on the day.
  final detail = Loaded<PersonDetail>();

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

  void choose({LifePlace? place, Lives? lives}) {
    if ((place ?? _place) == _place && (lives ?? _lives) == _lives) return;
    _place = place ?? _place;
    _lives = lives ?? _lives;
    _load();
    notify();
  }

  void openPerson(Personality person) {
    _open = person;
    load(detail, (request) => _api.person(person.code, cancellation: request));
    notify();
  }

  void close() {
    detail.clear();
    _open = null;
    notify();
  }

  void _load() => load(
    people,
    (request) => _api.people(
      day: _day,
      domain: domain,
      perspective: perspective,
      place: _place,
      lives: _lives,
      territoryId: _territory?.id,
      cancellation: request,
    ),
  );
}
