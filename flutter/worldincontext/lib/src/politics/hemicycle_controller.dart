import 'package:flutter_api_sdk/flutter_api_sdk.dart';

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

  Loaded<List<ChamberBallots>> _chambers = const Loaded.nothing();
  Loaded<List<ChamberBallots>> get chambers => _chambers;
  Cancellation? _chambersRequest;

  String? _chamberCode;

  /// Null until known, or when none has voted yet.
  ChamberBallots? get chamber {
    final all = _chambers.value ?? const <ChamberBallots>[];
    return all.where((one) => one.code == _chamberCode).firstOrNull ??
        all.firstOrNull;
  }

  String? _openId;
  String? get openId => _openId;

  Loaded<Ballot> _ballot = const Loaded.nothing();
  Loaded<Ballot> get ballot => _ballot;
  Cancellation? _ballotRequest;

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

  void show() {
    if (_shown) return;
    _shown = true;
    _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    _cancel();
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
    if (id == _openId && _ballot.error == null) return;
    _openId = id;
    _ballotRequest?.cancel();
    final request = _ballotRequest = Cancellation();
    // The seats of the ballot before stay until those of this one come.
    _ballot = Loaded.loading(_ballot.value);
    follow(
      request,
      _api.ballot(id, cancellation: request),
      (result) => _ballot = result,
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

  void clear() {
    _cancel();
    _shown = false;
    _chambers = const Loaded.nothing();
    _openId = null;
    _wanted = null;
    _ballot = const Loaded.nothing();
    _followed = null;
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_ballot.error != null && _chambers.value != null) return open(_openId!);
    _load();
    notify();
  }

  void _load() {
    _cancel();
    final request = _chambersRequest = Cancellation();
    // The ballots of another day must not stay under the new one.
    _chambers = const Loaded.loading();
    _openId = null;
    _ballot = const Loaded.nothing();
    follow(request, _api.ballots(day: _day, cancellation: request), (result) {
      _chambers = result;
      _openFirst();
    });
  }

  /// The last ballot of the day, or the last one whose votes are published.
  void _openFirst() {
    _ballotRequest?.cancel();
    _openId = null;
    _ballot = const Loaded.nothing();
    final ballots = chamber?.ballots ?? const <BallotSummary>[];
    final wanted = _wanted;
    _wanted = null;
    final first =
        ballots.where((one) => one.id == wanted).firstOrNull ??
        ballots.where((one) => one.tally.votesFor != null).firstOrNull ??
        ballots.firstOrNull;
    if (first != null) open(first.id);
  }

  void _cancel() {
    _chambersRequest?.cancel();
    _ballotRequest?.cancel();
  }

  @override
  void dispose() {
    _cancel();
    super.dispose();
  }
}
