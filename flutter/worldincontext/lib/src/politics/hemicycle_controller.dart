import '../loaded.dart';
import 'politics_api.dart';

/// One ballot of a chamber, seat by seat. Nothing is asked to the API until it is shown.
class HemicycleController extends LoadingController {
  HemicycleController(this._api, this._day);

  final PoliticsApi _api;

  DateTime _day;
  DateTime get day => _day;

  bool _shown = false;
  bool get shown => _shown;

  final chambers = Loaded<List<ChamberBallots>>();

  String? _chamberCode;

  /// Null until known, or when none has voted yet.
  ChamberBallots? get chamber {
    final all = chambers.value ?? const <ChamberBallots>[];
    return all.where((one) => one.code == _chamberCode).firstOrNull ??
        all.firstOrNull;
  }

  String? _openId;
  String? get openId => _openId;

  final ballot = Loaded<Ballot>();

  bool _byGroup = false;

  /// The colours are those of the groups instead of those of the votes.
  bool get byGroup => _byGroup;

  Person? _followed;

  /// Someone to find in each ballot.
  Person? get followed => _followed;

  /// The ballot to open once its day is loaded.
  String? _wanted;

  /// Opens this ballot the next time that its day is loaded.
  void want(String chamber, String id) {
    _chamberCode = chamber;
    _wanted = id;
  }

  /// Shows what an address says: the first ballot of the day if it names none.
  void restore({String? chamber, String? ballot, required bool byGroup}) {
    final isOpen =
        _shown &&
        ballot != null &&
        ballot == _openId &&
        (chamber == null || chamber == this.chamber?.code);
    _byGroup = byGroup;
    if (chamber != null) _chamberCode = chamber;
    if (!isOpen) {
      _wanted = ballot;
      // Otherwise it waits for the answer.
      if (_shown && !chambers.loading) _openFirst();
    }
    show();
    notify();
  }

  void show() {
    if (_shown) return;
    _shown = true;
    _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    cancelAll();
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_shown) _load();
  }

  void chooseChamber(String code) {
    if (code == chamber?.code) return;
    _chamberCode = code;
    _followed = null;
    _openFirst();
    notify();
  }

  void open(String id) {
    if (id == _openId && ballot.error == null) return;
    _openId = id;
    // The seats of the ballot before stay until those of this one come.
    load(
      ballot,
      (request) => _api.ballot(id, cancellation: request),
      keep: true,
    );
    notify();
  }

  void colour({required bool byGroup}) {
    _byGroup = byGroup;
    notify();
  }

  void followPerson(Person? person) {
    _followed = person;
    notify();
  }

  @override
  void clear() {
    _shown = false;
    _openId = null;
    _wanted = null;
    _followed = null;
    super.clear();
  }

  void _load() {
    _openId = null;
    ballot.clear();
    load(
      chambers,
      (request) => _api.ballots(day: _day, cancellation: request),
      then: _openFirst,
    );
  }

  /// The last ballot of the day, or the last one whose votes are published.
  void _openFirst() {
    _openId = null;
    ballot.clear();
    final ballots = chamber?.ballots ?? const <BallotSummary>[];
    final wanted = _wanted;
    _wanted = null;
    final first =
        ballots.where((one) => one.id == wanted).firstOrNull ??
        ballots.where((one) => one.tally.votesFor != null).firstOrNull ??
        ballots.firstOrNull;
    if (first != null) open(first.id);
  }
}
