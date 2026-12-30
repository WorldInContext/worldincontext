import 'dart:async';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'api.dart';
import 'lines.dart';
import 'layers.dart';
import 'config.dart';
import 'politics/elections_api.dart';
import 'politics/elections_controller.dart';
import 'history/events_controller.dart';
import 'culture/front_controller.dart';
import 'politics/hemicycle_controller.dart';
import 'links_controller.dart';
import 'loaded.dart';
import 'politics/network_controller.dart';
import 'politics/politics_api.dart';
import 'progress_controller.dart';
import 'race_controller.dart';

/// What the screen shows: a day, the map of that day, and the territory that is open.
class WorldController extends LoadingController {
  WorldController(this._api, {DateTime? today}) : today = today ?? _today() {
    events.addListener(notify);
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

  /// The events, on the same day.
  late final events = EventsController(_api, day);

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

  /// Shows this election on the map of its day.
  void openElection(String code, DateTime heldOn) {
    elections.choose(code);
    if (!elections.shown) {
      _colourBy('elections');
      _reveal('elections');
    }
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

  /// Shows what was happening at the time of [event], on the map.
  void openEvent(WorldEvent event) {
    final Bound(:earliest, :precision) = event.period.from;
    if (earliest != null) {
      // In the middle of the year when only the year is known.
      goTo(precision == 'day' ? earliest : DateTime.utc(earliest.year, 7));
    }
    final topic =
        topicOf('event:${event.kind}') ??
        Topic(
          code: 'event:${event.kind}',
          name: event.category,
          sector: '',
          line: Line.history,
        );
    _addLayer(topic);
    _reveal(topic.code);
    notify();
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

  /// The subjects of the lines. Loaded apart: the map does not wait for them.
  Loaded<List<Topic>> _topics = const Loaded.nothing();
  Loaded<List<Topic>> get topics => _topics;
  Cancellation? _topicsRequest;

  /// Those that can be looked at. An indicator is only there if it is published, and one that no
  /// import has counted yet is there too.
  List<Topic> get offered {
    final indicators = _indicators.value ?? const <Indicator>[];
    final all = _topics.value ?? const <Topic>[];
    final codes = {for (final one in all) one.code};
    final lines = {for (final one in all) one.sector: one.line};
    return [
      for (final one in all)
        if (one.family != 'indicator' || indicatorOf(one.key) != null) one,
      for (final one in indicators)
        if (!codes.contains('indicator:${one.code}'))
          Topic(
            code: 'indicator:${one.code}',
            name: one.name,
            sector: one.theme.isEmpty ? 'Autres chiffres' : one.theme,
            line: lines[one.theme] ?? Line.society,
          ),
    ];
  }

  Topic? topicOf(String? code) =>
      offered.where((topic) => topic.code == code).firstOrNull;

  /// What the territories are coloured by: the code of a topic, or null for their borders alone.
  String? _colour;
  Topic? get colour =>
      topicOf(_colour) ??
      (elections.shown
          ? const Topic(
              code: 'elections',
              name: 'Élections',
              sector: '',
              line: Line.politics,
            )
          : null);

  /// Whether the colours are those of [indicator].
  bool get showsIndicator =>
      _indicator != null && _colour == 'indicator:${_indicator!.code}';

  final _layers = <Layer>[];

  /// What is above the colours, the first one that was added first.
  List<Layer> get layers => List.unmodifiable(_layers);

  Layer? layerFor(String? code) =>
      _layers.where((layer) => layer.topic.code == code).firstOrNull;

  /// The line whose subjects are listed. Null when the panel is about something else.
  Line? _menu;
  Line? get menu => _menu;

  /// The code of the subject that the panel is about. Null for the territories.
  String? _focus;
  Topic? get subject => _menu != null || _focus == null
      ? null
      : active.where((topic) => topic.code == _focus).firstOrNull;

  /// The layer of [subject]. Null if it is a colour.
  Layer? get focus => layerFor(subject?.code);

  bool isActive(Topic topic) =>
      topic.code == _colour || layerFor(topic.code) != null;

  /// The subjects on the map: the colour first.
  List<Topic> get active => [?colour, for (final layer in _layers) layer.topic];

  bool hasActive(Line line) => active.any((topic) => topic.line == line);

  /// Whether subjects can be put on the map: it needs a perspective.
  bool get canDraw => _perspective != null;

  /// Shows [line] alone, with its main subject if none of them is there.
  void enterLine(Line line) {
    showMap();
    for (final topic in active) {
      if (topic.line != line) _remove(topic.code);
    }
    openMenu(line);
    _addFavourite(line);
  }

  /// Adds the main subject of [line] to those of the map, and takes none of them off.
  void crossLine(Line line) {
    showMap();
    openMenu(line);
    _addFavourite(line, above: _colour != null);
  }

  /// Takes all the subjects of [line] off the map.
  void leaveLine(Line line) {
    for (final topic in active) {
      if (topic.line == line) _remove(topic.code);
    }
    if (_menu == line) _menu = null;
    notify();
  }

  void openMenu(Line? line) {
    _menu = line;
    notify();
  }

  /// Only one that is drawn [above] the colours, to keep those of the map.
  void _addFavourite(Line line, {bool above = false}) {
    if (!canDraw || hasActive(line)) return;
    final all = [
      for (final topic in offered)
        if (topic.line == line &&
            (topic.kind == TopicKind.layer ||
                topic.kind == TopicKind.colour && !above))
          topic,
    ];
    final favourites = [
      for (final code in line.favourites)
        ...all.where((topic) => topic.code == code || topic.family == code),
    ];
    final found =
        favourites.where((topic) => topic.isKnown).firstOrNull ??
        favourites.firstOrNull ??
        all.firstOrNull;
    if (found != null) add(found);
  }

  /// Shows [topic], or takes it off the map.
  void toggle(Topic topic) {
    switch (topic.kind) {
      case TopicKind.page:
        switch (topic.family) {
          case 'ballots':
            showHemicycle();
          case 'declarations':
            showNetwork();
          default:
            showFront();
        }
      case TopicKind.profile:
        reveal(null);
      default:
        isActive(topic) ? remove(topic.code) : add(topic);
    }
  }

  void add(Topic topic) {
    if (!canDraw) return;
    topic.kind == TopicKind.colour ? _colourBy(topic.code) : _addLayer(topic);
    notify();
  }

  void _addLayer(Topic topic) {
    if (layerFor(topic.code) != null) return;
    final layer = layerOf(
      topic,
      api: _api,
      events: events,
      day: _known,
      perspective: _drawn,
    );
    if (layer == null) return;
    _layers.add(layer);
    // The events already tell it.
    if (layer.controller != events) layer.controller.addListener(notify);
  }

  /// One colour at a time: it takes the place of the other one.
  void _colourBy(String? code) {
    if (code == 'borders') {
      // It says so in the menu, and it is what is left without any other colour.
      _hideColour();
      _colour = code;
      return;
    }
    final family = code?.split(':').first;
    if (family == 'indicator') {
      if (indicatorOf(code!.substring('indicator:'.length))
          case final indicator?) {
        chooseIndicator(indicator);
      }
      return;
    }
    _hideColour();
    _colour = code;
    if (code != null) elections.show(referendums: family == 'referendums');
  }

  void _hideColour() {
    elections.hide();
    _colour = null;
  }

  void remove(String code) {
    _remove(code);
    notify();
  }

  void _remove(String code) {
    if (_focus == code) _focus = null;
    if (code == _colour) return _hideColour();
    if (layerFor(code) case final layer?) {
      _layers.remove(layer);
      layer.dispose();
    }
  }

  /// Leaves only the borders.
  void removeAll() {
    for (final topic in active) {
      _remove(topic.code);
    }
    notify();
  }

  /// The panel is about this subject, or about the territories if null.
  void reveal(String? code) {
    showMap();
    _reveal(code);
    notify();
  }

  void _reveal(String? code) {
    _menu = null;
    _focus = code;
  }

  /// A territory of the map was chosen: the subject of the panel keeps only its own, or else its
  /// profile opens.
  void touch(Territory territory) {
    if (focus case final layer? when layer.byTerritory) {
      return layer.lookIn(territory);
    }
    _reveal(elections.shown ? _colour : null);
    open(territory);
  }

  void _loadTopics() {
    _topicsRequest?.cancel();
    final request = _topicsRequest = Cancellation();
    _topics = Loaded.loading(_topics.value);
    follow(request, _api.topics(), (result) {
      _topics = result;
      // It was entered before its subjects were known.
      if (_menu case final line?) _addFavourite(line);
    });
  }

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
    if (_topics.value == null) _loadTopics();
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
      final before = _indicator?.code;
      _indicator = indicatorOf(before) ?? indicators.firstOrNull;
      if (before == null || _colour == 'indicator:$before') {
        _colour = switch (_indicator) {
          final one? => 'indicator:${one.code}',
          null => null,
        };
      }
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
    // It was entered before anything could be drawn.
    if (_menu case final line?) _addFavourite(line);
    notify();
  }

  /// Colours the map by [indicator], on the same day.
  void chooseIndicator(Indicator indicator) {
    elections.hide();
    _colour = 'indicator:${indicator.code}';
    if (indicator.code == _indicator?.code) return notify();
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
  DateTime get _known => isFuture ? today : day;

  void _followDay() {
    final known = _known;
    for (final layer in _layers) {
      layer.goTo(known);
    }
    events.goTo(known);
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
    _topicsRequest?.cancel();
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
    _clearLayers();
    _topics = const Loaded.nothing();
    _colour = null;
    _menu = null;
    _focus = null;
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
    events.clear();
    elections.clear();
    network.clear();
    hemicycle.clear();
    race.clear();
    progress.clear();
    front.clear();
    links.close();
    notify();
  }

  void _clearLayers() {
    for (final layer in _layers) {
      layer.dispose();
    }
    _layers.clear();
  }

  /// Asks again for what failed.
  void retry() {
    if (_topics.error != null) _loadTopics();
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
    _topicsRequest?.cancel();
    _clearLayers();
    _profileRequest?.cancel();
    _ranksRequest?.cancel();
    _governmentRequest?.cancel();
    _emblemsRequest?.cancel();
    _historyRequest?.cancel();
    _pastRequest?.cancel();
    events.dispose();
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
