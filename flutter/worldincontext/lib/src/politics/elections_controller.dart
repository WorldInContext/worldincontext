import 'dart:ui';

import 'elections_api.dart';
import '../loaded.dart';
import 'politics_view.dart' show voteColours;

/// The map to colour, once it is drawn.
typedef ElectionPlace = ({
  DateTime day,
  String perspective,
  String? within,

  /// The territories entered to reach this map. Empty for the whole map.
  Set<String> entered,

  /// The territories of the map.
  Set<String> drawn,
});

/// The last election held on the day of the map. Nothing is asked to the API until it is shown.
class ElectionsController extends LoadingController {
  ElectionsController(this._api);

  final ElectionsApi _api;

  bool _shown = false;
  bool get shown => _shown;

  final all = Loaded<Elections>();

  ElectionPlace? _place;

  /// The day of the map.
  DateTime? get day => _place?.day;

  /// Preferred to the others held before the day of the map. Null for the last one.
  String? _chosen;
  String? get chosen => _chosen;

  Election? _election;

  /// Null if none was held yet.
  Election? get election => _election;

  /// Who came first in the territories of the map.
  final leads = Loaded<Map<String, Summary>>();

  /// In the whole territory that voted.
  final whole = Loaded<ElectionResult>();

  String? _openId;
  String? get _localId => _openId ?? _place?.within;

  final _local = Loaded<ElectionResult>();

  /// In the territory that is open, else in the one whose divisions are on the map, else in the
  /// whole one.
  Loaded<ElectionResult> get result =>
      _localId == null || _localId == _election?.territoryId ? whole : _local;

  /// Whether only the referendums are offered.
  bool _referendums = false;

  void show({bool referendums = false}) {
    if (_shown && referendums == _referendums) return;
    _shown = true;
    _referendums = referendums;
    if (all.value == null) {
      _loadAll();
    } else {
      _follow();
    }
    notify();
  }

  void hide() {
    if (!_shown) return;
    all.cancel();
    // What was loading is asked again when the elections come back.
    _forget();
    _shown = false;
    notify();
  }

  /// The map that is drawn changed.
  void see(ElectionPlace place) {
    final before = (_election?.code, _localId);
    _place = place;
    _follow();
    // Another election already asked for it.
    if (_shown && before.$1 == _election?.code && before.$2 != _localId) {
      _loadLocal();
    }
  }

  /// A territory was opened, or closed if null.
  void openPlace(String? territoryId) {
    if (territoryId == _openId) return;
    _openId = territoryId;
    if (_shown) {
      final before = _election?.code;
      _follow();
      // Another election already asked for it.
      if (before == _election?.code) _loadLocal();
    }
    notify();
  }

  /// Keeps this one while the map is on its day. Null for the last one of the day.
  void choose(String? code) {
    _chosen = code;
    _follow();
    notify();
  }

  @override
  void clear() {
    _shown = false;
    _place = null;
    _chosen = null;
    _openId = null;
    _forget();
    super.clear();
  }

  /// The colour of each choice, by its code: the same on the whole map and in the panel.
  Map<String, Color> get colours {
    final votes = whole.value?.votes ?? const <Votes>[];
    var free = 0;
    return {
      for (final one in votes)
        one.code:
            one.color ??
            switch (one.code) {
              'yes' => voteColours['for']!,
              'no' => voteColours['against']!,
              _ => _palette[free++ % _palette.length],
            },
    };
  }

  static const _palette = [
    Color(0xFF1F6FB2),
    Color(0xFFD9722B),
    Color(0xFF2E9E5B),
    Color(0xFF8E5BB5),
    Color(0xFFC9A227),
    Color(0xFF2AA5A0),
    Color(0xFFC2477F),
    Color(0xFF7A5C3E),
  ];

  /// The territories that vote for more than their own assembly: the countries.
  Set<String> _countries = const {};

  /// The territories entered or open.
  Set<String> get _near => {...?_place?.entered, ?_openId};

  Iterable<Election> get _offered =>
      (all.value?.elections ?? const <Election>[]).where(
        (one) => !_referendums || one.kind == 'referendum',
      );

  /// The latest first: those of the territories entered or open, and else of every country. Those of
  /// the parts of a country are never all there, since there are hundreds of them.
  List<Election> get listed {
    final near = _near;
    final elsewhere = near.intersection(_countries).isEmpty;
    return [
      for (final one in _offered)
        if (near.contains(one.territoryId) ||
            one.code == _election?.code ||
            elsewhere &&
                (one.territoryId == null ||
                    _countries.contains(one.territoryId)))
          one,
    ];
  }

  /// The one to show: the last one of the territories entered, open, or on the map, in this order. That of a
  /// country has results in its parts, so it comes before that of a part.
  Election? _find() {
    final place = _place;
    final all = _offered;
    if (place == null) return null;
    final chosen = all.where((one) => one.code == _chosen).firstOrNull;
    final near = _near.intersection(_countries);
    if (chosen != null &&
        chosen.heldOn == place.day &&
        (near.isEmpty ||
            near.contains(chosen.territoryId) ||
            !_countries.contains(chosen.territoryId))) {
      return chosen;
    }
    Election? last(Set<String> territories) => all
        .where(
          (one) =>
              !one.heldOn.isAfter(place.day) &&
              territories.contains(one.territoryId),
        )
        .firstOrNull;
    return last(place.entered.intersection(_countries)) ??
        last(near) ??
        last(place.drawn.intersection(_countries)) ??
        last(place.entered) ??
        last(place.drawn);
  }

  ElectionPlace? _followed;

  void _follow() {
    if (!_shown) return;
    final found = _find();
    final changed = found?.code != _election?.code;
    if (changed) {
      _forget();
      _election = found;
      if (found != null) {
        _loadWhole();
        _loadLocal();
      }
    }
    if (found == null || !changed && identical(_followed, _place)) return;
    _followed = _place;
    _loadLeads();
  }

  void _forget() {
    _election = null;
    _followed = null;
    leads.clear();
    whole.clear();
    _local.clear();
  }

  void _loadAll() => load(
    all,
    (request) => _api.all(cancellation: request),
    then: () {
      _countries = {
        for (final one in all.value?.elections ?? const <Election>[])
          if (!const {'regional', 'local', 'municipal'}.contains(one.kind))
            ?one.territoryId,
      };
      _follow();
    },
  );

  void _loadLeads() {
    final code = _election!.code;
    final place = _place!;
    load(
      leads,
      (request) => _api.map(
        code,
        day: place.day,
        perspective: place.perspective,
        within: place.within,
        cancellation: request,
      ),
    );
  }

  void _loadWhole() {
    final Election(:code, :territoryId) = _election!;
    if (territoryId == null) return;
    load(
      whole,
      (request) => _api.result(code, territoryId, cancellation: request),
    );
  }

  void _loadLocal() {
    _local.clear();
    final election = _election;
    final place = _localId;
    if (election == null || place == null || place == election.territoryId) {
      return;
    }
    load(
      _local,
      (request) => _api.result(election.code, place, cancellation: request),
    );
  }
}
