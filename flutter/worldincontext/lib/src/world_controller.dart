import 'dart:async';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'economy/companies_controller.dart';
import 'config.dart';
import 'politics/elections_api.dart';
import 'politics/elections_controller.dart';
import 'history/events_controller.dart';
import 'culture/front_controller.dart';
import 'politics/hemicycle_controller.dart';
import 'culture/heritage_controller.dart';
import 'networks/infrastructures_controller.dart';
import 'links_controller.dart';
import 'loaded.dart';
import 'politics/network_controller.dart';
import 'politics/politics_api.dart';
import 'progress_controller.dart';
import 'race_controller.dart';
import 'economy/works_controller.dart';

/// What the screen shows: a day, the map of that day, and the territory that is open.
class WorldController extends LoadingController {
  WorldController(this._api, {DateTime? today}) : today = today ?? _today() {
    works.addListener(notify);
    companies.addListener(notify);
    events.addListener(notify);
    heritage.addListener(notify);
    infrastructures.addListener(notify);
    elections.addListener(notify);
    network.addListener(notify);
    hemicycle.addListener(notify);
    race.addListener(notify);
    progress.addListener(notify);
    front.addListener(notify);
    links.addListener(notify);
  }

  final WorldApi _api;

  PoliticsApi get politics => _api.politics;

  static DateTime _today() {
    final now = DateTime.now();
    return DateTime.utc(now.year, now.month, now.day);
  }

  final DateTime today;

  /// Null until the user or the timeline chose one.
  DateTime? _day;
  DateTime get day => _day ?? today;

  Timeline? _timeline;

  /// The public works, on the same day.
  late final works = WorksController(_api, day);

  /// The companies or the institutions, on the same day.
  late final companies = CompaniesController(_api, day);

  /// The events, on the same day.
  late final events = EventsController(_api, day);

  /// The world heritage and the monuments, on the same day.
  late final heritage = HeritageController(_api.heritage, day);

  /// The roads, airports and others, on the same day.
  late final infrastructures = InfrastructuresController(
    _api.infrastructures,
    day,
  );

  /// The last election of the map.
  late final elections = ElectionsController(_api.elections);

  /// Who declares what, on the same day. It takes the place of the map.
  late final network = NetworkController(politics, day);

  /// The votes of a chamber, on the same day. It takes the place of the map too.
  late final hemicycle = HemicycleController(politics, day);

  /// The countries ranked year after year. It has its own year, and takes the place of the map too.
  late final race = RaceController(_api);

  /// What is known of each country. It takes the place of the map too.
  late final progress = ProgressController(_api.progress);

  /// The front page of the same day. It takes the place of the map too.
  late final front = FrontController(_api, day);

  /// What ties the territory that is open to the others.
  late final links = LinksController(_api.links);

  void showMap() {
    network.hide();
    hemicycle.hide();
    race.hide();
    front.hide();
    progress.hide();
  }

  void showNetwork() {
    if (network.shown) return;
    showMap();
    network.show();
  }

  void showHemicycle() {
    if (hemicycle.shown) return;
    showMap();
    hemicycle.show();
  }

  /// Follows the country [follow], or the open one if none is followed yet.
  void showRace({String? follow}) {
    if (race.shown) return;
    showMap();
    if (follow != null || race.followed == null) {
      race.followCountry(follow ?? _openId);
    }
    race.show(_yearly);
  }

  void showFront() {
    if (front.shown) return;
    showMap();
    front.show();
  }

  /// Details the open country, if there is one.
  void showProgress() {
    if (progress.shown) return;
    showMap();
    progress.show(countryId: _openId);
  }

  /// Shows this ballot seat by seat, on its day.
  void openBallot(FrontBallot ballot) {
    showMap();
    goTo(ballot.day);
    hemicycle.want(ballot.chamber, ballot.id);
    showHemicycle();
  }

  /// The indicators whose countries can be ranked.
  List<Indicator> get racing => [
    for (final indicator in _indicators.value ?? const <Indicator>[])
      if (indicator.isYearly) indicator,
  ];

  /// The one of the map if it can be ranked.
  Indicator? get _yearly {
    final all = racing;
    return all.where((one) => one.code == _indicator?.code).firstOrNull ??
        all.firstOrNull;
  }

  /// The map in the middle of [year], with the figures of the race. Null without borders then.
  void Function()? mapOf(int year) {
    final day = DateTime.utc(year, 7);
    final period = this.period;
    if (period == null ||
        day.isBefore(period.first) ||
        day.isAfter(period.last)) {
      return null;
    }
    return () {
      goTo(day);
      if (race.indicator case final indicator?) chooseIndicator(indicator);
      showMap();
    };
  }

  /// One subject is shown at a time: the panel is about it.
  void toggleWorks() {
    companies.hide();
    events.hide();
    heritage.hide();
    infrastructures.hide();
    elections.hide();
    works.toggle();
  }

  void toggleOrganizations(OrganizationKind kind) {
    if (works.shown) works.toggle();
    events.hide();
    heritage.hide();
    infrastructures.hide();
    elections.hide();
    companies.toggle(kind, _drawn);
  }

  void toggleInfrastructures() {
    if (infrastructures.shown) return infrastructures.hide();
    if (works.shown) works.toggle();
    companies.hide();
    events.hide();
    elections.hide();
    heritage.hide();
    infrastructures.show(_drawn);
  }

  void toggleElections() {
    if (elections.shown) return elections.hide();
    if (works.shown) works.toggle();
    companies.hide();
    events.hide();
    heritage.hide();
    infrastructures.hide();
    elections.show();
  }

  /// Shows this election on the map of its day.
  void openElection(String code, DateTime heldOn) {
    elections.choose(code);
    if (!elections.shown) toggleElections();
    goTo(heldOn);
  }

  /// The last day to choose: today, or the end of the projections of the indicator.
  DateTime get _end {
    final ends = _timeline!.figures.map((range) => range.to);
    final last = ends.nonNulls.fold(
      today,
      (last, to) => to.isAfter(last) ? to : last,
    );
    // A measure stands until the next one, for a year at most: it says nothing of the future.
    final standing = DateTime.utc(today.year + 1, today.month, today.day);
    return last.isAfter(standing)
        ? DateTime.utc(last.year, last.month, last.day - 1)
        : today;
  }

  /// Only projections are known for this day.
  bool get isFuture => day.isAfter(today);

  void toggleEvents() {
    if (events.shown) return events.hide();
    if (works.shown) works.toggle();
    companies.hide();
    heritage.hide();
    infrastructures.hide();
    elections.hide();
    events.show();
  }

  void toggleHeritage() {
    if (heritage.shown) return heritage.hide();
    if (works.shown) works.toggle();
    companies.hide();
    events.hide();
    elections.hide();
    infrastructures.hide();
    heritage.show();
  }

  /// Shows what was happening at the time of [event], on the map.
  void openEvent(WorldEvent event) {
    final Bound(:earliest, :precision) = event.period.from;
    if (earliest != null) {
      // In the middle of the year when only the year is known.
      goTo(precision == 'day' ? earliest : DateTime.utc(earliest.year, 7));
    }
    if (!events.shown) toggleEvents();
  }

  /// The days that can be chosen, both included. Null until known, or without any border.
  ({DateTime first, DateTime last})? get period {
    final first = _timeline?.firstDay;
    if (first == null || first.isAfter(today)) return null;
    final last = _timeline!.lastDay;
    return (
      first: first,
      // The borders that are still valid are drawn in the future too.
      last: last == null
          ? _end
          : last.isAfter(today)
          ? today
          : last,
    );
  }

  /// The same for what does not need borders: it can be chosen before a perspective is.
  ({DateTime first, DateTime last}) get days =>
      period ?? (first: DateTime.utc(landmarks.last), last: today);

  /// Years of [period] with a shortcut: some landmarks, and where the figures start and end.
  List<int> get shortcuts {
    final period = this.period;
    if (period == null) return const [];
    final (:first, :last) = period;
    final years = {
      for (final year in landmarks)
        if (year >= first.year) year,
      for (final (:from, :to) in _figuresIn(first, last)) ...[
        from.year,
        to.year,
      ],
      if (last.isAfter(today)) today.year,
      last.year,
    };
    return years.where((year) => year <= last.year).toList()..sort();
  }

  /// The periods of the figures, both days included, cut to those of the borders.
  Iterable<({DateTime from, DateTime to})> _figuresIn(
    DateTime first,
    DateTime last,
  ) sync* {
    for (final (:from, :to) in _timeline!.figures) {
      final start = from == null || from.isBefore(first) ? first : from;
      final end = to == null || to.isAfter(last)
          ? last
          : DateTime.utc(to.year, to.month, to.day - 1);
      if (!start.isAfter(end)) yield (from: start, to: end);
    }
  }

  Loaded<List<Perspective>> _perspectives = const Loaded.nothing();
  Loaded<List<Perspective>> get perspectives => _perspectives;

  /// Null until there is only one or the user chose: none is neutral, so none is a default.
  Perspective? _perspective;
  Perspective? get perspective => _perspective;

  /// The territories entered one after the other, to see what they are divided into.
  final _entered = <({String id, Names names, Division division})>[];

  /// The one whose divisions are on the map. Null for the whole map.
  ({String id, Names names, Division division})? get inside =>
      _entered.lastOrNull;

  Loaded<WorldMap> _map = const Loaded.nothing();
  Loaded<WorldMap> get map => _map;
  Cancellation? _mapRequest;

  String? _openId;
  String? get openId => _openId;

  /// The names it had when it was opened, for the days without a profile.
  Names _openNames = const Names([]);
  Names get openNames => _profile.value?.names ?? _openNames;

  /// The key of the perspective of the map.
  String get _drawn => inside?.division.perspective ?? _perspective!.key;

  /// What the territory that is open is divided into, on this day.
  List<Division> get openDivisions =>
      _map.value?.territories
          .where((territory) => territory.id == _openId)
          .firstOrNull
          ?.divisions ??
      const [];

  Loaded<Profile> _profile = const Loaded.nothing();
  Loaded<Profile> get profile => _profile;
  Cancellation? _profileRequest;

  /// Where [openId] stands for each indicator. Loaded apart, and not needed to read the figures:
  /// nothing is said if it fails.
  Loaded<Map<String, Rank>> _ranks = const Loaded.nothing();
  Rank? rankOf(String indicator) => _ranks.value?[indicator];
  Cancellation? _ranksRequest;

  /// Who governs [openId] that day. Loaded apart: one can be known without the other.
  Loaded<List<Emblem>> _emblems = const Loaded.nothing();
  Loaded<List<Emblem>> get emblems => _emblems;
  Cancellation? _emblemsRequest;

  Loaded<Government> _government = const Loaded.nothing();
  Loaded<Government> get government => _government;
  Cancellation? _governmentRequest;

  /// What happened in [openId] at any time, inside its borders of that day. Loaded apart too.
  Loaded<Events> _history = const Loaded.nothing();
  Loaded<Events> get history => _history;
  Cancellation? _historyRequest;

  /// The elections held in [openId] until that day. Loaded apart too.
  Loaded<List<PastResult>> _past = const Loaded.nothing();
  Loaded<List<PastResult>> get past => _past;
  Cancellation? _pastRequest;

  Loaded<List<Indicator>> _indicators = const Loaded.nothing();
  Loaded<List<Indicator>> get indicators => _indicators;

  /// What the map compares. Null if none is published.
  Indicator? _indicator;
  Indicator? get indicator => _indicator;

  Indicator? indicatorOf(String? code) =>
      _indicators.value?.where((one) => one.code == code).firstOrNull;

  /// Loads what can be chosen, then the map. Also used to try again.
  Future<void> start() async {
    _perspectives = const Loaded.loading();
    _indicators = const Loaded.loading();
    notify();
    try {
      final (all, indicators) = await (
        _api.perspectives(),
        _api.indicators(),
      ).wait;
      final found = [
        for (final perspective in all)
          if (!perspective.byParent) perspective,
      ];
      _perspectives = Loaded.value(found);
      _indicators = Loaded.value(indicators);
      // The one chosen before may be gone.
      _indicator = indicatorOf(_indicator?.code) ?? indicators.firstOrNull;
      final only = found.length == 1 ? found.single : _perspective;
      if (only != null) return choosePerspective(only);
    } on ParallelWaitError<
      (List<Perspective>?, List<Indicator>?),
      (AsyncError?, AsyncError?)
    > catch (failures) {
      final (first, second) = failures.errors;
      final failure = (first ?? second)!;
      final error = failure.error;
      if (error is! ApiException) {
        Error.throwWithStackTrace(error, failure.stackTrace);
      }
      _perspectives = Loaded.failed(error);
      _indicators = Loaded.failed(error);
    }
    notify();
  }

  void choosePerspective(Perspective perspective) {
    _perspective = perspective;
    _entered.clear();
    _timeline = null;
    _map = const Loaded.nothing();
    _loadTimeline();
    notify();
  }

  /// Compares something else on the same day.
  void chooseIndicator(Indicator indicator) {
    if (indicator.code == _indicator?.code) return;
    _indicator = indicator;
    if (_perspective != null) _loadTimeline();
    notify();
  }

  void goTo(DateTime day) {
    if (day == this.day) return;
    _day = day;
    _followDay();
    // Otherwise the map follows the timeline.
    if (_perspective != null && !_timelineLoading) _loadMap();
    if (_openId != null) _loadOpened();
    notify();
  }

  /// Nobody knows the works, companies, infrastructures, events or votes of the future: they stay on today.
  void _followDay() {
    final known = isFuture ? today : day;
    works.goTo(known);
    companies.goTo(known);
    events.goTo(known);
    heritage.goTo(known);
    infrastructures.goTo(known);
    network.goTo(known);
    hemicycle.goTo(known);
    front.goTo(known);
  }

  void open(Territory territory) {
    _openId = territory.id;
    _openNames = territory.names;
    elections.openPlace(_openId);
    _loadOpened();
    notify();
  }

  /// Shows a [division] of the territory that is open, instead of the map it is on.
  void enter(Division division) {
    _entered.add((id: _openId!, names: openNames, division: division));
    _changeMap();
  }

  /// Comes back to the map where [inside] was entered.
  void leave() {
    _entered.removeLast();
    _changeMap();
  }

  void _changeMap() {
    close();
    // What was on the other map cannot be opened from this one.
    _map = const Loaded.nothing();
    _loadMap();
    notify();
  }

  void close() {
    _profileRequest?.cancel();
    _ranksRequest?.cancel();
    _governmentRequest?.cancel();
    _emblemsRequest?.cancel();
    _historyRequest?.cancel();
    _pastRequest?.cancel();
    _openId = null;
    elections.openPlace(null);
    links.close();
    notify();
  }

  /// Forgets everything but the day, when the user leaves.
  void clear() {
    _mapRequest?.cancel();
    _timelineLoading = false;
    _profileRequest?.cancel();
    _ranksRequest?.cancel();
    _governmentRequest?.cancel();
    _emblemsRequest?.cancel();
    _historyRequest?.cancel();
    _pastRequest?.cancel();
    _perspectives = const Loaded.nothing();
    _perspective = null;
    _entered.clear();
    _indicators = const Loaded.nothing();
    _indicator = null;
    _timeline = null;
    _map = const Loaded.nothing();
    _openId = null;
    _openNames = const Names([]);
    _profile = const Loaded.nothing();
    _ranks = const Loaded.nothing();
    _government = const Loaded.nothing();
    _emblems = const Loaded.nothing();
    _history = const Loaded.nothing();
    _past = const Loaded.nothing();
    works.clear();
    companies.clear();
    events.clear();
    heritage.clear();
    infrastructures.clear();
    elections.clear();
    network.clear();
    hemicycle.clear();
    race.clear();
    progress.clear();
    front.clear();
    links.close();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    final gone = switch (_map.error) {
      ApiErrorResponse(code: 'unknown_indicator') => true,
      _ => false,
    };
    if (_perspectives.error != null || gone) {
      start();
      return;
    }
    if (_map.error != null) _loadTimeline();
    if (_openId != null && _profile.error != null) _loadProfile();
    if (_openId != null && _government.error != null) _loadGovernment();
    if (_openId != null && _emblems.error != null) _loadEmblems();
    if (_openId != null && _history.error != null) _loadHistory();
    if (_openId != null && _past.error != null) _loadPast();
    if (links.links.error != null) links.retry();
    notify();
  }

  /// A change of day waits for the timeline, that loads the map.
  bool _timelineLoading = false;

  /// Finds the days with data, then loads the map of one of them.
  void _loadTimeline() {
    _mapRequest?.cancel();
    final request = _mapRequest = Cancellation();
    _map = Loaded.loading(_map.value);
    _timelineLoading = true;
    follow(
      request,
      _api.timeline(
        perspective: _perspective!.key,
        indicator: _indicator?.code,
        cancellation: request,
      ),
      (result) {
        _timelineLoading = false;
        final timeline = result.value;
        if (timeline == null) {
          _map = Loaded.failed(result.error!);
          return;
        }
        _timeline = timeline;
        if (period case (:final first, :final last)) {
          var day = _day ?? _timeline!.startDay ?? last;
          final from = _timeline!.figures.firstOrNull?.from;
          // Everything is projected: before, the map would be empty.
          if (from != null && from.isAfter(today) && day.isBefore(from)) {
            day = from;
          }
          _day = day.isBefore(first)
              ? first
              : day.isAfter(last)
              ? last
              : day;
          _followDay();
          // The countries of today, or the last ones of borders that stop before.
          progress.setPerspective(_perspective!.key);
          race.setMap(_perspective!.key, last.isAfter(today) ? today : last);
        }
        _loadMap();
      },
    );
  }

  void _loadMap() {
    _mapRequest?.cancel();
    final request = _mapRequest = Cancellation();
    _map = Loaded.loading(_map.value);
    follow(
      request,
      _api.map(
        day: day,
        perspective: _drawn,
        within: inside?.id,
        indicator: _indicator?.code,
        language: language,
        cancellation: request,
      ),
      (result) {
        _map = result;
        _followMap();
      },
    );
  }

  /// The elections are coloured on the map that is drawn, never on the one to come.
  void _followMap() {
    final map = _map.value;
    if (map == null) return;
    elections.see((
      day: isFuture ? today : day,
      perspective: _drawn,
      within: inside?.id,
      entered: {for (final one in _entered) one.id},
      drawn: {for (final territory in map.territories) territory.id},
    ));
  }

  void _loadOpened() {
    _loadProfile();
    _loadRanks();
    _loadGovernment();
    _loadEmblems();
    _loadHistory();
    _loadPast();
    // Nobody knows the links of the future.
    isFuture ? links.close() : links.open(_openId!, day);
  }

  void _loadPast() {
    _pastRequest?.cancel();
    final request = _pastRequest = Cancellation();
    _past = const Loaded.loading();
    follow(
      request,
      _api.elections.of(
        _openId!,
        day: isFuture ? today : day,
        cancellation: request,
      ),
      (result) => _past = result,
    );
  }

  void _loadRanks() {
    _ranksRequest?.cancel();
    final request = _ranksRequest = Cancellation();
    // The ranks of another day must not stay under the new one.
    _ranks = const Loaded.loading();
    follow(
      request,
      _api.ranks(
        _openId!,
        day: day,
        perspective: _drawn,
        within: inside?.id,
        cancellation: request,
      ),
      (result) => _ranks = result,
    );
  }

  void _loadHistory() {
    _historyRequest?.cancel();
    final request = _historyRequest = Cancellation();
    _history = const Loaded.loading();
    follow(
      request,
      _api.eventsOf(
        _openId!,
        day: day,
        perspective: _drawn,
        cancellation: request,
      ),
      (result) => _history = result,
    );
  }

  void _loadEmblems() {
    _emblemsRequest?.cancel();
    if (isFuture) {
      _emblems = const Loaded.nothing();
      return;
    }
    final request = _emblemsRequest = Cancellation();
    // The flag of another day must not stay under the new one.
    _emblems = const Loaded.loading();
    follow(
      request,
      _api.emblems(_openId!, day: day, cancellation: request),
      (result) => _emblems = result,
    );
  }

  void _loadGovernment() {
    _governmentRequest?.cancel();
    if (isFuture) {
      _government = const Loaded.nothing();
      return;
    }
    final request = _governmentRequest = Cancellation();
    // Those of another day must not stay under the new one.
    _government = const Loaded.loading();
    follow(
      request,
      _api.government(_openId!, day: day, cancellation: request),
      (result) => _government = result,
    );
  }

  void _loadProfile() {
    _profileRequest?.cancel();
    final request = _profileRequest = Cancellation();
    // The figures of another day must not stay under the new one.
    _profile = const Loaded.loading();
    follow(
      request,
      _api.profile(
        _openId!,
        day: day,
        language: language,
        cancellation: request,
      ),
      (result) => _profile = result,
    );
  }

  @override
  void dispose() {
    _mapRequest?.cancel();
    _profileRequest?.cancel();
    _ranksRequest?.cancel();
    _governmentRequest?.cancel();
    _emblemsRequest?.cancel();
    _historyRequest?.cancel();
    _pastRequest?.cancel();
    works.dispose();
    companies.dispose();
    events.dispose();
    heritage.dispose();
    infrastructures.dispose();
    elections.dispose();
    network.dispose();
    hemicycle.dispose();
    race.dispose();
    progress.dispose();
    front.dispose();
    links.dispose();
    super.dispose();
  }
}
