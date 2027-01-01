import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'address.dart';
import 'api.dart';
import 'lines.dart';
import 'layers.dart';
import 'config.dart';
import 'freshness.dart';
import 'culture/creations_api.dart';
import 'culture/people_api.dart';
import 'politics/elections_api.dart';
import 'politics/elections_controller.dart';
import 'history/events_controller.dart';
import 'culture/front_controller.dart';
import 'politics/hemicycle_controller.dart';
import 'links_api.dart';
import 'links_controller.dart';
import 'languages.dart';
import 'loaded.dart';
import 'politics/network_controller.dart';
import 'politics/politics_api.dart';
import 'progress_controller.dart';
import 'race_controller.dart';
import 'search_api.dart';
import 'search_controller.dart';
import 'ties.dart';

/// A territory whose divisions are on the map, drawn by this perspective.
typedef EnteredTerritory = ({String id, Names names, String perspective});

/// What the screen shows: a day, the map of that day, and the territory that is open.
class WorldController extends LoadingController {
  WorldController(this._api, {DateTime? today}) : today = today ?? _today() {
    for (final part in _parts) {
      part.addListener(notify);
    }
  }

  final WorldApi _api;

  PoliticsApi get politics => _api.politics;
  PeopleApi get people => _api.people;

  CreationsApi get creations => _api.creations;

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

  /// The general search, above any page.
  late final search = FindController(
    _api.search,
    () => (day: day, perspective: _perspective?.key),
  );

  late final _parts = <LoadingController>[
    events,
    elections,
    network,
    hemicycle,
    race,
    progress,
    front,
    links,
    search,
  ];

  void showMap() {
    // Another page was chosen before the perspective that an address waits for.
    if (_choices.value != null) _wanted = null;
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
    for (final indicator in indicators)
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

  final _choices =
      Loaded<({List<Perspective> perspectives, List<Indicator> indicators})>();

  /// Null until they are known.
  List<Perspective>? get perspectives => _choices.value?.perspectives;
  List<Indicator> get indicators => _choices.value?.indicators ?? const [];

  /// Null until there is only one or the user chose: none is neutral, so none is a default.
  Perspective? _perspective;
  Perspective? get perspective => _perspective;

  /// The territories entered one after the other, to see what they are divided into.
  final _entered = <EnteredTerritory>[];

  /// The one whose divisions are on the map. Null for the whole map.
  EnteredTerritory? get inside => _entered.lastOrNull;

  final map = Loaded<WorldMap>();

  /// The days with data. A change of day waits for them, and then for the map.
  final _dates = Loaded<Timeline>();

  bool get loading => _dates.loading || map.loading;

  /// Why there is no map.
  ApiException? get error =>
      loading ? null : _choices.error ?? _dates.error ?? map.error;

  String? _openId;
  String? get openId => _openId;

  /// The names it had when it was opened, for the days without a profile.
  Names _openNames = const Names([]);
  Names get openNames => profile.value?.names ?? _openNames;

  /// The key of the perspective of the map.
  String get _drawn => inside?.perspective ?? _perspective!.key;

  /// What the territory that is open is divided into, on this day.
  List<Division> get openDivisions =>
      map.value?.territories
          .where((territory) => territory.id == _openId)
          .firstOrNull
          ?.divisions ??
      const [];

  final profile = Loaded<Profile>();

  /// Where [openId] stands for each indicator. Loaded apart, and not needed to read the figures:
  /// nothing is said if it fails.
  final _ranks = Loaded<Map<String, Rank>>();
  Rank? rankOf(String indicator) => _ranks.value?[indicator];

  /// Who governs [openId] that day. Loaded apart: one can be known without the other.
  final emblems = Loaded<List<Emblem>>();
  final government = Loaded<Government>();

  /// The Wikidata item of [openId] that day. Loaded apart: nothing else waits for it.
  final item = Loaded<String?>();

  /// What happened in [openId] at any time, inside its borders of that day. Loaded apart too.
  final history = Loaded<Events>();

  /// The elections held in [openId] until that day. Loaded apart too.
  final past = Loaded<List<PastResult>>();

  /// The subjects of the lines. Loaded apart: the map does not wait for them.
  final topics = Loaded<List<Topic>>();

  /// Those that can be looked at. An indicator is only there if it is published, and one that no
  /// import has counted yet is there too.
  List<Topic> get offered {
    final all = topics.value ?? const <Topic>[];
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
      ties: ties,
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

  /// How fresh each source is, by code. Nothing is said of it while it is not known.
  ///
  /// It is apart, for what is above the screen: this controller notifies while that is built.
  final freshness = ValueNotifier<Map<String, Freshness>>(const {});
  final _freshness = Loaded<Map<String, Freshness>>();

  void _loadTopics() => load(
    topics,
    (_) => _api.topics(),
    keep: true,
    // It was entered before its subjects were known.
    then: () {
      final isFromAddress = _late?.line != null;
      _restoreTopics();
      if (!isFromAddress) _addMenuFavourite();
    },
  );

  void _addMenuFavourite() {
    if (_menu case final line?) _addFavourite(line);
  }

  /// What the map compares. Null if none is published.
  Indicator? _indicator;
  Indicator? get indicator => _indicator;

  Indicator? indicatorOf(String? code) =>
      indicators.where((one) => one.code == code).firstOrNull;

  /// Loads what can be chosen, then the map. Also used to try again.
  Future<void> start() {
    if (topics.value == null) _loadTopics();
    load(
      _freshness,
      (_) => _api.freshness(),
      keep: true,
      then: () => freshness.value = _freshness.value ?? const {},
    );
    final started = load(_choices, (_) async {
      final perspectives = _api.perspectives();
      final indicators = _api.indicators();
      await Future.wait([perspectives, indicators, _translateNames()]);
      return (
        perspectives: [
          for (final perspective in await perspectives)
            if (!perspective.byParent) perspective,
        ],
        indicators: await indicators,
      );
    }, then: _choose);
    notify();
    return started;
  }

  /// Loads the names of the database in the language of the application. They stay in French if the
  /// API does not give them.
  Future<void> _translateNames() async {
    final asked = language;
    if (asked == Language.french) return;
    try {
      final found = await _api.translations(asked.code);
      if (language != asked) return;
      names = found;
      notify();
    } on ApiException {
      // The next start tries again.
    }
  }

  void _choose() {
    final found = perspectives;
    if (found == null) return;
    if (_wanted != null) return _restore();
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
    if (only != null) choosePerspective(only);
  }

  void choosePerspective(Perspective perspective) {
    _perspective = perspective;
    if (_wanted != null) return _restore();
    _entered.clear();
    _timeline = null;
    map.clear();
    _loadTimeline();
    // It was entered before anything could be drawn.
    _addMenuFavourite();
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
    if (_perspective != null && !_dates.loading) _loadMap();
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
    _loadedFor = null;
    elections.openPlace(_openId);
    _loadOpened();
    notify();
  }

  /// Shows a [division] of the territory that is open, instead of the map it is on.
  void enter(Division division) {
    _entered.add((
      id: _openId!,
      names: openNames,
      perspective: division.perspective,
    ));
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
    map.clear();
    _loadMap();
    notify();
  }

  void close() {
    for (final answer in [
      profile,
      _ranks,
      emblems,
      item,
      government,
      history,
      past,
    ]) {
      answer.clear();
    }
    _openId = null;
    _loadedFor = null;
    elections.openPlace(null);
    links.clear();
    notify();
  }

  /// Forgets everything but the day, when the user leaves. An address that still waits for the API
  /// is kept: it opens once the user has signed in.
  @override
  void clear() {
    _late = null;
    _mark = null;
    _loadedFor = null;
    _perspective = null;
    _entered.clear();
    _clearLayers();
    _colour = null;
    _menu = null;
    _focus = null;
    _indicator = null;
    _timeline = null;
    _openId = null;
    _openNames = const Names([]);
    for (final part in _parts) {
      part.clear();
    }
    super.clear();
  }

  void _clearLayers() {
    for (final layer in _layers) {
      layer.dispose();
    }
    _layers.clear();
  }

  @override
  void retry() {
    if (error case ApiErrorResponse(code: 'unknown_indicator')) {
      start();
      return;
    }
    links.retry();
    super.retry();
  }

  @override
  void translate() {
    unawaited(_translateNames());
    askAgain(map);
    askAgain(profile);
    for (final (index, one) in _entered.indexed) {
      final names = Loaded<Profile>();
      load(
        names,
        (request) => _api.profile(
          one.id,
          day: day,
          language: language.code,
          cancellation: request,
        ),
        then: () {
          // The reader can have left it in the meantime.
          if (names.value case final profile?
              when _entered.elementAtOrNull(index) == one) {
            _entered[index] = (
              id: one.id,
              names: profile.names,
              perspective: one.perspective,
            );
          }
        },
      );
    }
    for (final part in _parts) {
      part.translate();
    }
  }

  /// Finds the days with data, then loads the map of one of them.
  void _loadTimeline() {
    map.cancel();
    load(
      _dates,
      (request) => _api.timeline(
        perspective: _perspective!.key,
        indicator: _indicator?.code,
        cancellation: request,
      ),
      then: _followTimeline,
    );
  }

  void _followTimeline() {
    final timeline = _dates.value;
    if (timeline == null) {
      // The profile says why it cannot be shown.
      if (_openId != null && _loadedFor == null) _loadOpened();
      return map.clear();
    }
    _timeline = timeline;
    if (period case (:final first, :final last)) {
      var day = _day ?? timeline.startDay ?? last;
      final from = timeline.figures.firstOrNull?.from;
      // Everything is projected: before, the map would be empty.
      if (from != null && from.isAfter(today) && day.isBefore(from)) day = from;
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
    if (_openId != null && _loadedFor == null) _loadOpened();
    _loadMap();
  }

  void _loadMap() => load(
    map,
    (request) => _api.map(
      day: day,
      perspective: _drawn,
      within: inside?.id,
      indicator: _indicator?.code,
      language: language.code,
      cancellation: request,
    ),
    keep: true,
    then: _followMap,
  );

  /// The elections are coloured on the map that is drawn, never on the one to come.
  void _followMap() {
    final map = this.map.value;
    if (map == null) return;
    if (identical(_openNames, _loadingNames)) {
      _openNames = _namesIn(map, _openId);
    }
    elections.see((
      day: isFuture ? today : day,
      perspective: _drawn,
      within: inside?.id,
      entered: {for (final one in _entered) one.id},
      drawn: {for (final territory in map.territories) territory.id},
    ));
  }

  void _loadOpened() {
    final id = _openId!;
    _loadedFor = (day, _drawn);
    load(
      profile,
      (request) => _api.profile(
        id,
        day: day,
        language: language.code,
        cancellation: request,
      ),
    );
    load(
      _ranks,
      (request) => _api.ranks(
        id,
        day: day,
        perspective: _drawn,
        within: inside?.id,
        cancellation: request,
      ),
    );
    load(
      history,
      (request) => _api.eventsOf(
        id,
        day: day,
        perspective: _drawn,
        cancellation: request,
      ),
    );
    load(
      past,
      (request) => _api.elections.of(id, day: _known, cancellation: request),
    );
    load(item, (request) => _api.itemOf(id, day: day, cancellation: request));
    // Nobody knows who will govern, nor the links of the future.
    if (isFuture) {
      government.clear();
      emblems.clear();
      links.clear();
      return;
    }
    load(
      government,
      (request) => _api.government(id, day: day, cancellation: request),
    );
    load(
      emblems,
      (request) => _api.emblems(id, day: day, cancellation: request),
    );
    links.open(id, day);
  }

  /// Those of a territory that an address only names by its code, until they are known.
  static const _loadingNames = Names(['…']);

  /// What an address asks, until the API said what can be chosen.
  WorldAddress? _wanted;

  /// The same for its topics, that come apart.
  WorldAddress? _late;

  /// What to open in the topic of the panel, once it is in the answer.
  ({String topic, String? around, String? id})? _mark;

  /// The day and the perspective of what is known of [openId]. Null if nothing was asked.
  (DateTime, String)? _loadedFor;

  bool _isBusy = false;

  /// Whether what is shown still follows from an address, not from the user.
  bool get isRestoring => _wanted != null || _late != null;

  /// What is shown, without the windows.
  WorldAddress get address {
    if (_wanted case final wanted?) return wanted;
    if (_choices.value == null) return const WorldAddress();
    final borders = _perspective?.key;
    if (network.shown) {
      return WorldAddress(
        page: WorldPage.network,
        day: _day,
        borders: borders,
        chamber: network.chosenChamber,
        kind: network.chosenKind ?? WorldAddress.allKinds,
        node: network.openKey,
      );
    }
    if (hemicycle.shown) {
      final ballot = hemicycle.openId;
      return WorldAddress(
        page: WorldPage.hemicycle,
        day: _day,
        borders: borders,
        chamber: ballot == null ? null : hemicycle.chamber?.code,
        ballot: ballot,
        byGroup: hemicycle.byGroup,
      );
    }
    if (race.shown) {
      return WorldAddress(
        page: WorldPage.race,
        day: _day,
        borders: borders,
        indicator: race.indicator?.code,
        // It would change at every step of the race.
        year: race.playing ? null : race.year,
        country: race.followedId,
      );
    }
    if (progress.shown) {
      return WorldAddress(
        page: WorldPage.progress,
        day: _day,
        borders: borders,
        country: progress.countryId,
      );
    }
    if (front.shown) {
      return WorldAddress(page: WorldPage.front, day: _day, borders: borders);
    }
    final late = _late;
    final layer = focus;
    return WorldAddress(
      day: _day,
      borders: borders,
      entered: [
        for (final one in _entered) (id: one.id, perspective: one.perspective),
      ],
      color: _colour ?? WorldAddress.noColor,
      election: elections.shown ? elections.chosen : null,
      layers: late?.layers ?? [for (final layer in _layers) layer.topic.code],
      line: _menu?.name,
      subject: late != null ? late.subject : subject?.code,
      filter: late != null ? late.filter : layer?.filter,
      around: late != null
          ? late.around
          : layer?.territory?.id ?? (layer == null ? null : _mark?.around),
      mark: late != null
          ? late.mark
          : layer?.openId ?? (layer == null ? null : _mark?.id),
      place: _openId,
    );
  }

  /// Shows what [address] says, as soon as the API answers.
  void show(WorldAddress address) {
    _wanted = address;
    if (_choices.value != null) _restore();
    notify();
  }

  /// From the monuments to their companies, and back.
  late final ties = Ties(_api, day: () => _known, onMap: openPage);

  /// Opens something on the whole map of the same day. The colour and the other subjects stay.
  void openPage(PartyPage page) {
    showMap();
    final now = address;
    show(
      WorldAddress(
        day: now.day,
        borders: now.borders,
        color: now.color,
        election: now.election,
        layers: {...now.layers, page.topic}.toList(),
        subject: page.topic,
        mark: page.id,
      ),
    );
  }

  /// Opens a territory that was found, on the map of a day when it can be seen. The colour and the
  /// subjects stay.
  void openFound(SearchResult result) {
    final map = result.map;
    if (map == null) return;
    showMap();
    final now = address;
    show(
      WorldAddress(
        day: result.day,
        borders: map.perspective,
        entered: map.entered,
        color: now.color,
        election: now.election,
        layers: now.layers,
        place: result.key,
      ),
    );
  }

  void _restore() {
    final address = _wanted!;
    final found = perspectives!;
    final perspective = found.length == 1
        ? found.single
        : found.where((one) => one.key == address.borders).firstOrNull ??
              _perspective;
    // None is neutral: the user chooses first.
    if (perspective == null && address.page == WorldPage.map) {
      if (address.place != null ||
          address.entered.isNotEmpty ||
          address.layers.isNotEmpty) {
        return;
      }
    }
    _wanted = null;
    _isBusy = true;
    if (address.page != WorldPage.map) {
      _restoreMap(perspective, address, _colour, _entered.toList());
      _restorePage(address);
    } else {
      _restoreMap(perspective, address, address.color, [
        for (final one in address.entered)
          (
            id: one.id,
            perspective: one.perspective,
            names:
                _entered
                    .where((known) => known.id == one.id)
                    .firstOrNull
                    ?.names ??
                _loadingNames,
          ),
      ]);
      showMap();
      _openPlace(address.place);
      _menu = Line.values.asNameMap()[address.line];
      _focus = address.subject;
      _late = address;
      _restoreTopics();
    }
    _isBusy = false;
    notify();
  }

  /// The borders, the day, the territories entered and the colour. Only what changes is asked
  /// again.
  void _restoreMap(
    Perspective? perspective,
    WorldAddress address,
    String? colour,
    List<EnteredTerritory> entered,
  ) {
    const prefix = 'indicator:';
    final before = (_perspective?.key, _indicator?.code);
    final (dayBefore, insideBefore) = (day, inside?.id);
    final isFirst = _indicator == null;
    _indicator =
        indicatorOf(
          colour != null && colour.startsWith(prefix)
              ? colour.substring(prefix.length)
              : null,
        ) ??
        indicatorOf(_indicator?.code) ??
        indicators.firstOrNull;
    _day = address.day ?? _day;
    if (perspective?.key != _perspective?.key) {
      _timeline = null;
      map.clear();
    }
    _perspective = perspective;
    _entered
      ..clear()
      ..addAll(perspective == null ? const [] : entered);
    if (inside?.id != insideBefore) map.clear();

    if (address.page == WorldPage.map) elections.choose(address.election);
    if (colour == null ? isFirst : colour.startsWith(prefix)) {
      elections.hide();
      _colour = _indicator == null ? null : '$prefix${_indicator!.code}';
    } else if (colour == WorldAddress.noColor) {
      _hideColour();
    } else if (colour != null && colour != _colour) {
      final isKnown = const {
        'borders',
        'elections',
        'referendums',
      }.contains(colour.split(':').first);
      _colourBy(isKnown ? colour : null);
    }

    _followDay();
    if (perspective == null) return;
    if (_timeline == null && !_dates.loading ||
        before != (perspective.key, _indicator?.code)) {
      _loadTimeline();
    } else if (!_dates.loading &&
        (day != dayBefore || inside?.id != insideBefore)) {
      _loadMap();
    }
    _nameEntered();
  }

  /// An address has no names: those of the territories entered are on the map before each one.
  void _nameEntered() {
    for (final (index, one) in _entered.indexed) {
      if (!identical(one.names, _loadingNames)) continue;
      final parent = index == 0 ? null : _entered[index - 1];
      final answer = Loaded<WorldMap>();
      load(
        answer,
        (request) => _api.map(
          day: day,
          perspective: parent?.perspective ?? _perspective!.key,
          within: parent?.id,
          indicator: null,
          language: language.code,
          cancellation: request,
        ),
        then: () {
          final place = _entered.indexOf(one);
          final map = answer.value;
          if (place < 0) return;
          _entered[place] = (
            id: one.id,
            perspective: one.perspective,
            names: map == null ? const Names([]) : _namesIn(map, one.id),
          );
        },
      );
    }
  }

  static Names _namesIn(WorldMap map, String? id) =>
      map.territories
          .where((territory) => territory.id == id)
          .firstOrNull
          ?.names ??
      const Names([]);

  void _openPlace(String? id) {
    if (id == null || _perspective == null) {
      if (_openId != null) close();
      return;
    }
    if (id != _openId) {
      _openId = id;
      _loadedFor = null;
      _openNames = switch (map.value) {
        final map? => _namesIn(map, id),
        null => _loadingNames,
      };
      elections.openPlace(id);
    }
    if (_loadedFor == (day, _drawn)) return;
    // Otherwise the timeline loads it, once it has said which day it is.
    _loadedFor = null;
    if (_timeline != null && !_dates.loading) _loadOpened();
  }

  void _restorePage(WorldAddress address) {
    final WorldAddress(:page, :country) = address;
    final isShown = switch (page) {
      WorldPage.map => true,
      WorldPage.race => race.shown,
      WorldPage.progress => progress.shown,
      WorldPage.hemicycle => hemicycle.shown,
      WorldPage.network => network.shown,
      WorldPage.front => front.shown,
    };
    if (!isShown) showMap();
    switch (page) {
      case WorldPage.map:
        break;
      case WorldPage.race:
        race
          ..restore(
            indicator: racing
                .where((one) => one.code == address.indicator)
                .firstOrNull,
            year: address.year,
            followedId: country,
          )
          ..show(_yearly);
      case WorldPage.progress:
        progress.show(countryId: country);
        if (progress.countryId != country) progress.choose(country);
      case WorldPage.hemicycle:
        hemicycle.restore(
          chamber: address.chamber,
          ballot: address.ballot,
          byGroup: address.byGroup,
        );
      case WorldPage.network:
        network.restore(
          chamber: address.chamber,
          kind: address.kind,
          node: address.node,
        );
      case WorldPage.front:
        front.show();
    }
  }

  /// The topics of an address, once the API has named them.
  void _restoreTopics() {
    final address = _late;
    if (address == null || topics.value == null) return;
    _late = null;
    final WorldAddress(:layers, :subject) = address;
    for (final layer in _layers.toList()) {
      if (!layers.contains(layer.topic.code)) _remove(layer.topic.code);
    }
    if (canDraw) {
      for (final code in layers) {
        if (topicOf(code) case final topic?
            when topic.kind == TopicKind.layer) {
          _addLayer(topic);
        }
      }
    }
    int place(Layer layer) => layers.indexOf(layer.topic.code);
    _layers.sort((a, b) => place(a).compareTo(place(b)));
    // Removing its layer forgot it, if it was not there.
    _focus = subject;
    final layer = layerFor(subject);
    if (layer == null) return;
    _mark = null;
    if (layer.openId != null && layer.openId != address.mark) layer.close();
    if (layer.territory != null && layer.territory!.id != address.around) {
      layer.lookIn(null);
    }
    if (layer.filter != address.filter) layer.filter = address.filter;
    _mark = (topic: layer.topic.code, around: address.around, id: address.mark);
    _openMark();
  }

  /// Opens [_mark] as soon as it can be. One that is not there on this day waits for another day,
  /// until something else is chosen.
  void _openMark() {
    final mark = _mark;
    if (mark == null) return;
    final layer = focus;
    if (layer == null || layer.topic.code != mark.topic) {
      _mark = null;
      return;
    }
    if (mark.around != null && layer.territory == null) {
      final territory = map.value?.territories
          .where((territory) => territory.id == mark.around)
          .firstOrNull;
      if (territory == null || !layer.byTerritory) return;
      _mark = (topic: mark.topic, around: null, id: mark.id);
      return layer.lookIn(territory);
    }
    if (layer.loading) return;
    if (mark.id case final id? when layer.openId == null) {
      // It tells this controller, that must not open it twice.
      _mark = null;
      layer.open(id);
      if (layer.openId == null) _mark = mark;
      return;
    }
    _mark = null;
  }

  @override
  void notify() {
    // What is half restored is not a view.
    if (_isBusy) return;
    _openMark();
    super.notify();
  }

  @override
  void dispose() {
    _clearLayers();
    freshness.dispose();
    for (final part in _parts) {
      part.dispose();
    }
    super.dispose();
  }
}
