import 'package:flutter/widgets.dart';
import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';

import 'api.dart';
import 'culture/heritage_controller.dart';
import 'culture/heritage_panel.dart';
import 'culture/creations_api.dart';
import 'culture/creations_controller.dart';
import 'culture/creations_panel.dart';
import 'culture/people_api.dart';
import 'culture/people_controller.dart';
import 'culture/people_panel.dart';
import 'economy/companies_controller.dart';
import 'economy/companies_panel.dart';
import 'economy/works_controller.dart';
import 'economy/works_panel.dart';
import 'format.dart';
import 'history/events_controller.dart';
import 'history/events_panel.dart';
import 'lines.dart';
import 'loaded.dart';
import 'networks/infrastructures_controller.dart';
import 'networks/infrastructures_panel.dart';
import 'languages.dart';
import 'ties.dart';

/// A text that credits a source, and the code of the source if the answer gives it.
typedef Credit = ({String text, String? source});

List<Credit> _cited(List<String>? citations) => [
  for (final text in citations ?? const <String>[]) (text: text, source: null),
];

/// A subject that is on the map, above the colour of the territories. Several of them can be.
///
/// To add a subject, write its layer here, name it in [layerOf], and say in [Topic.kind] that it
/// is one.
abstract class Layer {
  Layer(this.topic);

  final Topic topic;

  LoadingController get controller;
  bool get loading;

  void goTo(DateTime day);

  /// The answer that the marks come from.
  Object? get _answer;
  Iterable<MapMark> _marks();

  Object? _marked;
  List<MapMark> _kept = const [];

  /// The same list until the answer changes: the map groups them again only then.
  List<MapMark> get marks {
    final answer = _answer;
    if (answer == null) return const [];
    if (!identical(answer, _marked)) {
      _marked = answer;
      _kept = [..._marks()];
    }
    return _kept;
  }

  MapMark _mark({
    required String id,
    required String label,
    required LatLng point,
    int count = 1,
    IconData? icon,
  }) => MapMark(
    // The marks of all the layers are together on the map.
    id: '${topic.code}/$id',
    label: label,
    point: point,
    count: count,
    icon: icon ?? topic.icon,
    color: topic.line.color,
  );

  /// The end of the identifier of the mark that is open. Null if none is.
  String? get openId;

  /// Nothing if it is not in the answer.
  void open(String id);
  void close();

  /// What keeps only a part of the answer: a search, or a category. Null for all of it.
  String? get filter => null;
  set filter(String? filter) {}

  /// What the marks count, in several words.
  String get counted;

  /// The credits of the marks.
  Iterable<Credit> get credits;

  /// Whether a territory of the map keeps only its own, and which one does.
  bool get byTerritory => false;
  Territory? get territory => null;
  void lookIn(Territory? territory) {}

  /// The list, or what is open.
  Widget panel({required ValueChanged<DateTime> onDay});

  void dispose() => controller.dispose();
}

void _open<T>(Iterable<T>? found, ValueChanged<T> open) {
  if (found?.firstOrNull case final one?) open(one);
}

/// The layer of [topic]. Null if it is not something to put on the map.
Layer? layerOf(
  Topic topic, {
  required WorldApi api,
  required EventsController events,
  required Ties ties,
  required DateTime day,
  required String perspective,
}) => switch (topic.family) {
  'public-works' => WorksLayer(
    topic,
    WorksController(api, day, WorkNature.works),
  ),
  'public-purchases' => WorksLayer(
    topic,
    WorksController(api, day, WorkNature.purchases),
  ),
  'public-grants' => WorksLayer(
    topic,
    WorksController(api, day, WorkNature.grants),
  ),
  'companies' || 'institutions' => CompaniesLayer(
    topic,
    CompaniesController(
      api,
      day,
      kind: OrganizationKind.values.byName(topic.code),
      perspective: perspective,
    ),
    ties,
  ),
  'event' => EventsLayer(topic, events),
  'heritage' => HeritageLayer(
    topic,
    HeritageController(api.heritage, day, topic.key),
    ties,
  ),
  'creations' => CreationsLayer(
    topic,
    CreationsController(
      api.creations,
      api.people,
      day,
      domain: topic.key,
      perspective: perspective,
    ),
  ),
  'people' => PeopleLayer(
    topic,
    PeopleController(
      api.people,
      day,
      domain: topic.key,
      perspective: perspective,
    ),
  ),
  'infrastructure' => InfrastructuresLayer(
    topic,
    InfrastructuresController(
      api.infrastructures,
      day,
      code: topic.key,
      perspective: perspective,
    ),
    ties,
  ),
  _ => null,
};

class WorksLayer extends Layer {
  WorksLayer(super.topic, this.controller);

  @override
  final WorksController controller;

  @override
  bool get loading => controller.places.loading;

  @override
  void goTo(DateTime day) => controller.goTo(day);

  @override
  WorkPlaces? get _answer => controller.places.value;

  @override
  Iterable<MapMark> _marks() => [
    for (final place in _answer!.places)
      if (place.point case final point?)
        _mark(
          id: '${place.id}',
          label: formatPlace(place),
          point: point,
          count: place.works,
        ),
  ];

  @override
  String? get openId => controller.open?.id.toString();

  @override
  void open(String id) => _open(
    _answer?.places.where((place) => '${place.id}' == id),
    controller.openPlace,
  );

  @override
  void close() => controller.close();

  @override
  String? get filter => controller.search.isEmpty ? null : controller.search;

  @override
  set filter(String? filter) => controller.searchFor(filter ?? '');

  @override
  String get counted => controller.nature.many;

  @override
  Iterable<Credit> get credits => _cited(_answer?.pointSources);

  @override
  Widget panel({required ValueChanged<DateTime> onDay}) =>
      WorksPanel(works: controller, onDay: onDay);
}

class CompaniesLayer extends Layer {
  CompaniesLayer(super.topic, this.controller, this.ties);

  final Ties ties;

  @override
  final CompaniesController controller;

  @override
  bool get loading => controller.companies.loading;

  @override
  void goTo(DateTime day) => controller.goTo(day);

  @override
  Companies? get _answer => controller.companies.value;

  @override
  Iterable<MapMark> _marks() => [
    for (final company in _answer!.companies)
      _mark(
        id: company.id,
        label: formatCompany(company),
        point: company.point,
      ),
  ];

  @override
  String? get openId => controller.open?.id;

  @override
  void open(String id) => _open(
    _answer?.companies.where((company) => company.id == id),
    controller.openCompany,
  );

  @override
  void close() => controller.close();

  @override
  String get counted => controller.kind.many;

  @override
  Iterable<Credit> get credits => [
    for (final source in _answer?.sources ?? const <Source>[])
      (text: source.name, source: source.code),
  ];

  @override
  bool get byTerritory => true;

  @override
  Territory? get territory => controller.territory;

  @override
  void lookIn(Territory? territory) => controller.lookIn(territory);

  @override
  Widget panel({required ValueChanged<DateTime> onDay}) =>
      CompaniesPanel(companies: controller, ties: ties);
}

class HeritageLayer extends Layer {
  HeritageLayer(super.topic, this.controller, this.ties);

  final Ties ties;

  @override
  final HeritageController controller;

  @override
  bool get loading => controller.sites.loading;

  @override
  void goTo(DateTime day) => controller.goTo(day);

  @override
  Object? get _answer => controller.sites.value;

  @override
  Iterable<MapMark> _marks() => [
    for (final site in controller.sites.value!.sites)
      if (site.point case final point?)
        _mark(id: '${site.id}', label: site.name, point: point),
  ];

  @override
  String? get openId => controller.open?.id.toString();

  @override
  void open(String id) => _open(
    controller.sites.value?.sites.where((site) => '${site.id}' == id),
    controller.openSite,
  );

  @override
  void close() => controller.close();

  @override
  String get counted => texts.heritageMany;

  @override
  Iterable<Credit> get credits => [
    for (final source in controller.sites.value?.sources ?? const <Source>[])
      (text: source.name, source: source.code),
  ];

  @override
  Widget panel({required ValueChanged<DateTime> onDay}) =>
      HeritagePanel(heritage: controller, ties: ties, onDay: onDay);
}

/// The known people, or the places of the life of the one that is open.
class PeopleLayer extends Layer {
  PeopleLayer(super.topic, this.controller);

  @override
  final PeopleController controller;

  @override
  bool get loading => controller.people.loading || controller.detail.loading;

  @override
  void goTo(DateTime day) => controller.goTo(day);

  @override
  Object? get _answer => controller.detail.value ?? controller.people.value;

  @override
  Iterable<MapMark> _marks() {
    if (controller.detail.value case final life?) {
      // One mark for each place, with the first thing that happened there.
      final places = <LatLng, String>{};
      for (final step in life.steps) {
        if (step.point case final point?) {
          places.putIfAbsent(
            point,
            () => [
              stepLabel(step.kind),
              if (step.location.isNotEmpty) step.location,
            ].join(' : '),
          );
        }
      }
      return [
        for (final (index, MapEntry(key: point, value: label))
            in places.entries.indexed)
          _mark(id: '$_place$index', label: label, point: point),
      ];
    }
    return [
      for (final person in controller.people.value!.people)
        if (person.point case final point?)
          _mark(id: person.code, label: person.name, point: point),
    ];
  }

  /// Starts the identifier of a place of a life: no person has it.
  static const _place = '#';

  @override
  String? get openId => controller.open?.code;

  @override
  void open(String id) {
    // A place of the life that is open: its steps are already in the panel.
    if (id.startsWith(_place)) return;
    _open(
      controller.people.value?.people.where((person) => person.code == id),
      controller.openPerson,
    );
  }

  @override
  void close() => controller.close();

  @override
  String? get filter {
    final chosen = [
      if (controller.lives != Lives.day) controller.lives.name,
      if (controller.place != LifePlace.life) controller.place.name,
    ];
    return chosen.isEmpty ? null : chosen.join('-');
  }

  @override
  set filter(String? filter) {
    final chosen = filter?.split('-') ?? const [];
    controller.choose(
      lives: Lives.values.asNameMap()[chosen.firstOrNull] ?? Lives.day,
      place: LifePlace.values.asNameMap()[chosen.lastOrNull] ?? LifePlace.life,
    );
  }

  @override
  String get counted =>
      controller.detail.value == null ? texts.peopleMany : texts.lifePlacesMany;

  @override
  Iterable<Credit> get credits => [
    for (final source
        in controller.detail.value?.sources ??
            controller.people.value?.sources ??
            const <Source>[])
      (text: source.name, source: source.code),
  ];

  @override
  bool get byTerritory => true;

  @override
  Territory? get territory => controller.territory;

  @override
  void lookIn(Territory? territory) => controller.lookIn(territory);

  @override
  Widget panel({required ValueChanged<DateTime> onDay}) =>
      PeoplePanel(people: controller, title: topic.name);
}

/// The known discoveries or works.
class CreationsLayer extends Layer {
  CreationsLayer(super.topic, this.controller);

  @override
  final CreationsController controller;

  @override
  bool get loading => controller.creations.loading;

  @override
  void goTo(DateTime day) => controller.goTo(day);

  @override
  KnownCreations? get _answer => controller.creations.value;

  @override
  Iterable<MapMark> _marks() => [
    for (final creation in _answer!.creations)
      if (creation.point case final point?)
        _mark(id: creation.code, label: creation.name, point: point),
  ];

  @override
  String? get openId => controller.open?.code;

  @override
  void open(String id) => _open(
    _answer?.creations.where((creation) => creation.code == id),
    controller.openCreation,
  );

  @override
  void close() => controller.close();

  @override
  String? get filter =>
      controller.made == Made.past ? null : controller.made.name;

  @override
  set filter(String? filter) =>
      controller.choose(Made.values.asNameMap()[filter] ?? Made.past);

  @override
  String get counted => texts.creationsMany;

  @override
  Iterable<Credit> get credits => [
    for (final source in _answer?.sources ?? const <Source>[])
      (text: source.name, source: source.code),
  ];

  @override
  bool get byTerritory => true;

  @override
  Territory? get territory => controller.territory;

  @override
  void lookIn(Territory? territory) => controller.lookIn(territory);

  @override
  Widget panel({required ValueChanged<DateTime> onDay}) =>
      CreationsPanel(creations: controller, title: topic.name);
}

class InfrastructuresLayer extends Layer {
  InfrastructuresLayer(super.topic, this.controller, this.ties);

  final Ties ties;

  @override
  final InfrastructuresController controller;

  @override
  bool get loading => controller.kinds.loading || controller.found.loading;

  @override
  void goTo(DateTime day) => controller.goTo(day);

  @override
  Object? get _answer => controller.points;

  @override
  Iterable<MapMark> _marks() => [
    for (final point in controller.points)
      _mark(
        id: point.id,
        label: formatInfrastructure(point),
        point: point.point,
      ),
  ];

  @override
  String? get openId => controller.open?.id;

  @override
  void open(String id) => _open(
    controller.points.where((point) => point.id == id),
    controller.openPoint,
  );

  @override
  void close() => controller.close();

  @override
  String? get filter => controller.category;

  @override
  set filter(String? filter) => controller.chooseCategory(filter);

  @override
  String get counted => topic.name.toLowerCase();

  @override
  Iterable<Credit> get credits => [
    for (final source in controller.found.value?.sources ?? const <Source>[])
      (text: source.publisher, source: source.code),
  ];

  @override
  bool get byTerritory => true;

  @override
  Territory? get territory => controller.territory;

  @override
  void lookIn(Territory? territory) => controller.lookIn(territory);

  @override
  Widget panel({required ValueChanged<DateTime> onDay}) => InfrastructuresPanel(
    infrastructures: controller,
    ties: ties,
    onDay: onDay,
  );
}

/// The events of one category. All the categories come in one answer, that they share.
class EventsLayer extends Layer {
  EventsLayer(super.topic, this.controller) {
    controller.show(topic.key);
  }

  @override
  final EventsController controller;

  @override
  bool get loading => controller.events.loading || controller.zones.loading;

  /// The controller is already told.
  @override
  void goTo(DateTime day) {}

  /// The areas that say where the fighting was.
  List<ConflictZone> get zones => EventsPanel.hasZones(topic.key)
      ? controller.zones.value?.zones ?? const []
      : const [];

  // The marks also depend on the zones, that come with the events of the same day.
  @override
  Object? get _answer => controller.zones.loading
      ? null
      : controller.events.value == null
      ? null
      : controller.zones.value ?? controller.events.value;

  Iterable<WorldEvent> get _events =>
      controller.events.value!.events.where((event) => event.kind == topic.key);

  /// The conflict zones already show where the fights and their wars were: a mark in the middle
  /// of a country would say something else.
  bool _isMarked(WorldEvent event) =>
      zones.isEmpty ||
      event.kind != 'fight' && !zones.any((zone) => zone.id == event.id);

  @override
  Iterable<MapMark> _marks() {
    final places = <int, (EventPlace, String)>{
      for (final event in _events)
        if (_isMarked(event))
          for (final place in event.places)
            if (place.point != null)
              // An epicentre has no name that means something. The latest one comes last.
              place.id: (place, event.isEarthquake ? event.title : place.name),
    };
    return [
      for (final (place, label) in places.values)
        _mark(id: '${place.id}', label: label, point: place.point!),
    ];
  }

  @override
  String? get openId => controller.place?.id.toString();

  @override
  void open(String id) => _open(
    controller.events.value == null
        ? null
        : _events
              .expand((event) => event.places)
              .where((place) => '${place.id}' == id),
    controller.lookIn,
  );

  @override
  void close() => controller.lookIn(null);

  @override
  String get counted => texts.placesAffected;

  @override
  Iterable<Credit> get credits => _cited(controller.events.value?.pointSources);

  @override
  Widget panel({required ValueChanged<DateTime> onDay}) =>
      EventsPanel(events: controller, kind: topic.key, title: topic.name);

  @override
  void dispose() => controller.hide(topic.key);
}
