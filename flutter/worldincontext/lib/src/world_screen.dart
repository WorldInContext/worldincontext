import 'dart:math';

import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'economy/companies_controller.dart';
import 'economy/companies_panel.dart';
import 'politics/elections_api.dart';
import 'politics/elections_controller.dart';
import 'history/events_controller.dart';
import 'format.dart';
import 'culture/heritage_controller.dart';
import 'icons.dart';
import 'culture/front_view.dart';
import 'politics/hemicycle_view.dart';
import 'networks/infrastructures_api.dart';
import 'networks/infrastructures_controller.dart';
import 'links_api.dart';
import 'politics/network_view.dart';
import 'parts.dart';
import 'progress_view.dart';
import 'race_view.dart';
import 'side_panel.dart';
import 'economy/works_controller.dart';
import 'economy/works_panel.dart' show WorkTexts;
import 'world_controller.dart';

class WorldScreen extends StatelessWidget {
  const WorldScreen({
    super.key,
    required this.themes,
    required this.world,
    this.onSignOut,
  });

  final ThemeController themes;
  final WorldController world;

  /// Null when there is no user.
  final VoidCallback? onSignOut;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: ListenableBuilder(
        listenable: world,
        builder: (context, _) => Column(
          children: [
            AppHeader(
              themes: themes,
              onSignOut: onSignOut,
              views: [
                ShownButton(
                  label: 'Carte',
                  icon: Icons.public,
                  shown:
                      !world.network.shown &&
                      !world.hemicycle.shown &&
                      !world.race.shown &&
                      !world.progress.shown &&
                      !world.front.shown,
                  onPressed: world.showMap,
                ),
                ShownButton(
                  label: 'Réseau',
                  icon: Icons.hub_outlined,
                  shown: world.network.shown,
                  onPressed: world.showNetwork,
                ),
                ShownButton(
                  label: 'Hémicycle',
                  icon: Icons.how_to_vote_outlined,
                  shown: world.hemicycle.shown,
                  onPressed: world.showHemicycle,
                ),
                ShownButton(
                  label: 'Course',
                  icon: Icons.leaderboard_outlined,
                  shown: world.race.shown,
                  onPressed: world.showRace,
                ),
                ShownButton(
                  label: 'Une',
                  icon: Icons.newspaper,
                  shown: world.front.shown,
                  onPressed: world.showFront,
                ),
                ShownButton(
                  label: 'Avancement',
                  icon: Icons.checklist,
                  shown: world.progress.shown,
                  onPressed: world.showProgress,
                ),
              ],
            ),
            Expanded(
              child: world.front.shown
                  ? FrontView(
                      front: world.front,
                      indicators: world.indicators.value ?? const [],
                      cursor: DayCursor(world: world, days: world.days),
                      onBallot: world.openBallot,
                      onEvent: (event) {
                        world
                          ..showMap()
                          ..openEvent(event);
                      },
                      onRace: (territoryId) =>
                          world.showRace(follow: territoryId),
                    )
                  : world.progress.shown
                  ? _Progress(world: world)
                  : world.race.shown
                  ? _Race(world: world)
                  : world.hemicycle.shown
                  ? HemicycleView(
                      hemicycle: world.hemicycle,
                      api: world.politics,
                      cursor: DayCursor(world: world, days: world.days),
                      onDay: world.goTo,
                    )
                  : world.network.shown
                  ? NetworkView(
                      network: world.network,
                      api: world.politics,
                      cursor: DayCursor(world: world, days: world.days),
                    )
                  : SplitLayout(
                      main: _MapArea(world: world),
                      side: Padding(
                        padding: const EdgeInsets.all(12),
                        child: SidePanel(world: world),
                      ),
                    ),
            ),
          ],
        ),
      ),
    ),
  );
}

/// While it is not known which countries exist.
Widget _withoutCountries(WorldController world) {
  final error = world.perspectives.error ?? world.map.error;
  return error != null
      ? Failure(error: error, onRetry: world.retry)
      : world.perspective == null && world.perspectives.value != null
      ? Padding(
          padding: const EdgeInsets.all(12),
          child: PerspectivePanel(world: world),
        )
      : world.map.value != null
      ? const Empty('Aucune frontière n’est connue sur cette carte.')
      : const Waiting();
}

class _Progress extends StatelessWidget {
  const _Progress({required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) => world.progress.perspective == null
      ? _withoutCountries(world)
      : ProgressView(progress: world.progress);
}

class _Race extends StatelessWidget {
  const _Race({required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    // The race needs a map, that says which countries exist.
    if (world.race.at == null) {
      return _withoutCountries(world);
    }
    return RaceView(
      race: world.race,
      indicators: world.racing,
      mapOf: world.mapOf,
    );
  }
}

class AppHeader extends StatelessWidget {
  const AppHeader({
    super.key,
    required this.themes,
    this.onSignOut,
    this.views = const [],
  });

  final ThemeController themes;
  final VoidCallback? onSignOut;

  /// The ways to look at the data. On a phone, they take the place of the title.
  final List<ShownButton> views;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) =>
        _row(context, narrow: constraints.maxWidth < 600 && views.isNotEmpty),
  );

  static const _title = Text(
    'WorldInContext',
    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
  );

  Widget _row(BuildContext context, {required bool narrow}) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
    child: Row(
      spacing: 8,
      children: [
        if (!narrow) const Icon(AppIcons.logo),
        if (views.isEmpty)
          const Expanded(child: _title)
        else ...[
          if (!narrow) ...const [_title, SizedBox(width: 8)],
          Expanded(
            child: ButtonStrip(
              children: [
                for (final view in views)
                  // Without icons, a phone shows that there is one more on the right.
                  if (narrow)
                    ShownButton(
                      label: view.label,
                      shown: view.shown,
                      onPressed: view.onPressed,
                    )
                  else
                    view,
              ],
            ),
          ),
        ],
        ActionButton(
          label: 'Apparence',
          icon: Icons.palette_outlined,
          iconOnly: narrow,
          variant: Variant.outlined,
          tone: Tone.neutral,
          onPressed: () => showModal<void>(
            context,
            title: 'Apparence',
            maxWidth: 460,
            builder: (_) => ThemeSettingsView(
              controller: themes,
              labels: const ThemeSettingsLabels(
                system: 'Système',
                light: 'Clair',
                dark: 'Sombre',
                primary: 'Couleur primaire',
                secondary: 'Couleur secondaire',
                radius: 'Arrondi des angles',
                borderWidth: 'Épaisseur des bordures',
                reset: 'Oublier mes changements',
              ),
            ),
          ),
        ),
        if (onSignOut != null)
          ActionButton(
            label: 'Se déconnecter',
            icon: Icons.logout,
            iconOnly: true,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: onSignOut,
          ),
      ],
    ),
  );
}

class _MapArea extends StatelessWidget {
  const _MapArea({required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    final territories = world.map.value?.territories ?? const <Territory>[];
    final WorldController(
      :works,
      :companies,
      :events,
      :infrastructures,
      :heritage,
      :elections,
    ) = world;
    final marked =
        works.shown ||
        companies.shown ||
        events.shown ||
        infrastructures.shown ||
        heritage.shown;
    // Those of the map that is shown, until the one of another indicator arrives.
    final indicator = world.indicatorOf(world.map.value?.indicator);
    // Its partners take the place of the figures of the indicator.
    final linked = marked || elections.shown ? null : world.links.drawn;
    final partners = linked == null ? null : _partners(context, linked);
    final scale =
        indicator == null || marked || elections.shown || linked != null
        ? null
        : _scaleOf(context, indicator);
    final land = MapStyle.of(context).land;
    final leads = elections.leads.value ?? const {};
    final colours = elections.shown
        ? elections.colours
        : const <String, Color>{};
    return Column(
      children: [
        Expanded(
          child: Stack(
            children: [
              GeoMap(
                labels: const GeoMapLabels(
                  map: 'Carte du monde. La liste donne les mêmes territoires.',
                  zoomIn: 'Zoomer',
                  zoomOut: 'Dézoomer',
                  showAll: 'Tout afficher',
                ),
                place: world.map.value?.within,
                // The panel is about the works: the territories are only a background.
                selectedId: works.shown || events.shown || heritage.shown
                    ? null
                    : companies.shown
                    ? companies.territory?.id
                    : infrastructures.shown
                    // Lines are hard to see on the colour of what is chosen.
                    ? infrastructures.lines.isEmpty
                          ? infrastructures.territory?.id
                          : null
                    : world.openId,
                areas: events.shown ? _zones(context, events) : const [],
                lines: infrastructures.shown
                    ? _lines(context, infrastructures)
                    : const [],
                marks: works.shown
                    ? _marks(works)
                    : companies.shown
                    ? _companyMarks(companies)
                    : events.shown
                    ? _eventMarks(events)
                    : heritage.shown
                    ? _heritageMarks(heritage)
                    : infrastructures.shown
                    ? _infrastructureMarks(infrastructures)
                    : const [],
                selectedMarkId: works.shown
                    ? works.open?.id.toString()
                    : events.shown
                    ? events.place?.id.toString()
                    : heritage.shown
                    ? heritage.open?.id.toString()
                    : infrastructures.shown
                    ? infrastructures.open?.id
                    : companies.open?.id,
                onMarkSelected: (id) => events.shown
                    ? events.lookIn(_eventPlaces(events)[id])
                    : heritage.shown
                    ? heritage.openSite(
                        heritage.sites.value!.sites.firstWhere(
                          (site) => '${site.id}' == id,
                        ),
                      )
                    : works.shown
                    ? works.openPlace(
                        works.places.value!.places.firstWhere(
                          (place) => '${place.id}' == id,
                        ),
                      )
                    : infrastructures.shown
                    ? infrastructures.openPoint(
                        infrastructures.points.firstWhere(
                          (point) => point.id == id,
                        ),
                      )
                    : companies.openCompany(
                        companies.companies.value!.companies.firstWhere(
                          (company) => company.id == id,
                        ),
                      ),
                onSelected: (id) {
                  final territory = territories.firstWhere(
                    (territory) => territory.id == id,
                  );
                  companies.shown
                      ? companies.lookIn(territory)
                      : infrastructures.shown
                      ? infrastructures.lookIn(territory)
                      : world.open(territory);
                },
                features: [
                  for (final territory in territories)
                    MapFeature(
                      id: territory.id,
                      label: formatNames(territory.names),
                      shape: territory.shape,
                      enabled:
                          companies.shown ||
                          infrastructures.shown ||
                          !marked &&
                              (territory.canOpen ||
                                  leads.containsKey(territory.id)),
                      color: elections.shown
                          ? switch (leads[territory.id]?.leading) {
                              [final only] =>
                                colours[only.code] ?? _otherChoice,
                              [_, ...] => _otherChoice,
                              _ => land,
                            }
                          : switch (territory.figure?.value) {
                              _ when partners != null =>
                                partners[territory.id] ?? land,
                              _ when scale == null => null,
                              null => land,
                              final value => scale.colorOf(num.parse(value)),
                            },
                      uncertain: !territory.certain,
                    ),
                ],
              ),
              // Before, the panel asks for a perspective.
              if (world.perspective != null)
                Positioned(
                  left: 16,
                  top: 16,
                  right: 72, // the buttons of the map
                  child: ButtonStrip(
                    children: [
                      if (world.indicator case final chosen?
                          when !marked &&
                              !elections.shown &&
                              world.indicators.value!.length > 1)
                        ActionButton(
                          label: chosen.name,
                          icon:
                              AppIcons.ofTheme(chosen.theme) ?? Icons.bar_chart,
                          variant: Variant.glass,
                          tone: Tone.neutral,
                          onPressed: () => showModal<void>(
                            context,
                            title: 'Choisir un indicateur',
                            maxWidth: 460,
                            builder: (_) => IndicatorChoice(
                              indicators: world.indicators.value!,
                              chosen: world.indicator,
                              onChosen: world.chooseIndicator,
                            ),
                          ),
                        ),
                      for (final (label, icon, shown, toggle) in [
                        (
                          'Travaux et subventions',
                          AppIcons.works,
                          works.shown,
                          world.toggleWorks,
                        ),
                        for (final kind in OrganizationKind.values)
                          (
                            OrganizationTexts.of(kind).title,
                            OrganizationTexts.of(kind).icon,
                            companies.kind == kind,
                            () => world.toggleOrganizations(kind),
                          ),
                        (
                          'Patrimoine',
                          AppIcons.heritage,
                          heritage.shown,
                          world.toggleHeritage,
                        ),
                        (
                          'Événements',
                          Icons.history_edu,
                          events.shown,
                          world.toggleEvents,
                        ),
                        (
                          'Infrastructures',
                          Icons.route,
                          infrastructures.shown,
                          world.toggleInfrastructures,
                        ),
                        (
                          'Élections',
                          AppIcons.elections,
                          elections.shown,
                          world.toggleElections,
                        ),
                      ])
                        ShownButton(
                          label: label,
                          icon: icon,
                          shown: shown,
                          idle: Variant.glass,
                          onPressed: toggle,
                        ),
                    ],
                  ),
                ),
              if (world.map.value case final map?)
                Positioned(
                  left: 16,
                  right: 16,
                  bottom: 16,
                  child: _Legend(
                    map: map,
                    indicator: elections.shown ? null : indicator,
                    elections: elections.shown ? elections : null,
                    linked: linked,
                    linkedTo:
                        world.links.party?.name ?? formatNames(world.openNames),
                    counted: works.shown
                        ? WorkTexts.of(works.nature).many
                        : companies.shown
                        ? OrganizationTexts.of(companies.kind!).many
                        : events.shown
                        ? 'lieux touchés'
                        : heritage.shown
                        ? 'sites'
                        : infrastructures.shown &&
                              infrastructures.points.isNotEmpty
                        ? infrastructures.kind!.name.toLowerCase()
                        : null,
                    infrastructures: infrastructures.shown
                        ? infrastructures
                        : null,
                    zones:
                        events.shown &&
                        (events.zones.value?.zones.isNotEmpty ?? false),
                    points: works.shown
                        ? works.places.value?.pointSources ?? const []
                        : companies.shown
                        ? [
                            for (final source
                                in companies.companies.value?.sources ??
                                    const <Source>[])
                              source.name,
                          ]
                        : events.shown
                        ? events.events.value?.pointSources ?? const []
                        : heritage.shown
                        ? [
                            for (final source
                                in heritage.sites.value?.sources ??
                                    const <EventSource>[])
                              source.name,
                          ]
                        : infrastructures.shown
                        ? [
                            for (final source
                                in infrastructures.found.value?.sources ??
                                    const <InfrastructureSource>[])
                              source.publisher,
                          ]
                        : const [],
                  ),
                ),
              if (world.map.loading ||
                  elections.shown &&
                      (elections.all.loading || elections.leads.loading) ||
                  works.shown && works.places.loading ||
                  companies.shown && companies.companies.loading ||
                  heritage.shown && heritage.sites.loading ||
                  events.shown &&
                      (events.events.loading || events.zones.loading) ||
                  infrastructures.shown &&
                      (infrastructures.kinds.loading ||
                          infrastructures.found.loading))
                const Positioned(
                  left: 0,
                  right: 0,
                  top: 0,
                  child: LinearProgressIndicator(
                    semanticsLabel: 'Chargement de la carte',
                  ),
                ),
            ],
          ),
        ),
        // Without borders there is nothing to choose.
        if (world.period case final days?) DayCursor(world: world, days: days),
      ],
    );
  }
}

/// Chooses the day of the whole screen.
class DayCursor extends StatelessWidget {
  const DayCursor({super.key, required this.world, required this.days});

  final WorldController world;
  final ({DateTime first, DateTime last}) days;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
    child: TimeCursor(
      day: world.day,
      firstDay: days.first,
      lastDay: days.last,
      bookmarks: world.shortcuts,
      format: formatDay,
      onChanged: world.goTo,
      labels: const TimeCursorLabels(
        year: 'Année',
        previousYear: 'Année précédente',
        nextYear: 'Année suivante',
        chooseDay: 'Choisir un jour',
      ),
    ),
  );
}

ColorScale _scaleOf(BuildContext context, Indicator indicator) => ColorScale(
  ThemeTokens.of(context).palette,
  limits: indicator.limits,
  high: indicator.high,
  low: indicator.low,
);

/// From a thousandth of the largest partner: a few of them have most of the trade of a country.
ColorScale _linkScale(BuildContext context, LinkGroup group) {
  final most = group.links.fold(0, (most, link) => max(most, link.value ?? 0));
  return ColorScale(
    ThemeTokens.of(context).palette,
    limits: {
      for (final part in most < 1000 ? [10, 3] : [1000, 100, 30, 10, 3])
        _rounded(most / part),
    }.toList(),
  );
}

/// Down to its first digit, to be read in a legend.
num _rounded(num value) {
  if (value < 1) return 1;
  final step = pow(10, (log(value) / ln10).floor());
  return (value / step).round() * step;
}

/// The colour of each partner, by the key of its territory.
Map<String, Color> _partners(BuildContext context, LinkGroup group) {
  final full = ThemeTokens.of(context).palette.primary;
  final scale = group.total == null ? null : _linkScale(context, group);
  return {
    for (final link in group.links)
      link.partner.key: scale == null || link.value == null
          ? full
          : scale.colorOf(link.value!),
  };
}

/// What the colours of the partners mean.
class _LinksKey extends StatelessWidget {
  const _LinksKey(this.group, {required this.of});

  final LinkGroup group;
  final String of;

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 4,
    children: [
      Text(
        [
          '${sentence(of)} : ${group.name}',
          if (group.period case final period?) formatPeriod(period),
        ].join(', '),
        style: const TextStyle(fontWeight: FontWeight.w700),
      ),
      if (group.total == null)
        _Swatch(
          ThemeTokens.of(context).palette.primary,
          MapStyle.of(context).landBorder,
          formatCount(group.links.length, 'pays', 'pays'),
        )
      else
        ScaleLegend(
          scale: _linkScale(context, group),
          format: (value) => formatLinkValue(value.round(), group.unit),
          classWidth: 72,
        ),
    ],
  );
}

final _marksOf = Expando<List<MapMark>>();

/// Kept with the answer they come from: the map groups them again only when they change.
List<MapMark> _marks(WorksController works) {
  final places = works.places.value;
  if (places == null) return const [];
  return _marksOf[places] ??= [
    for (final place in places.places)
      if (place.point case final point?)
        MapMark(
          id: '${place.id}',
          label: formatPlace(place),
          point: point,
          count: place.works,
          icon: AppIcons.works,
        ),
  ];
}

final _companyMarksOf = Expando<List<MapMark>>();

List<MapMark> _companyMarks(CompaniesController companies) {
  final found = companies.companies.value;
  if (found == null) return const [];
  return _companyMarksOf[found] ??= [
    for (final company in found.companies)
      MapMark(
        id: company.id,
        label: formatCompany(company),
        point: company.point,
        icon: OrganizationTexts.of(companies.kind!).icon,
      ),
  ];
}

final _heritageMarksOf = Expando<List<MapMark>>();

List<MapMark> _heritageMarks(HeritageController heritage) {
  final found = heritage.sites.value;
  if (found == null) return const [];
  return _heritageMarksOf[found] ??= [
    for (final site in found.sites)
      if (site.point case final point?)
        MapMark(
          id: '${site.id}',
          label: site.name,
          point: point,
          icon: AppIcons.heritage,
        ),
  ];
}

/// The places of the events of the day that can be drawn, by the identifier of their mark.
///
/// The conflict zones already show where the fights and their wars were: a mark in the middle of
/// a country would say something else.
Map<String, EventPlace> _eventPlaces(EventsController events) {
  final zones = {
    for (final zone in events.zones.value?.zones ?? const <ConflictZone>[])
      zone.id,
  };
  return {
    for (final event in events.events.value?.events ?? const <WorldEvent>[])
      if (zones.isEmpty || event.kind != 'fight' && !zones.contains(event.id))
        for (final place in event.places)
          if (place.point != null) '${place.id}': place,
  };
}

/// Kept with the zones, that come with the events of the same day.
final _eventMarksOf = Expando<List<MapMark>>();

List<MapMark> _eventMarks(EventsController events) {
  // The marks also depend on the zones.
  final found = events.events.value;
  if (found == null || events.zones.loading) return const [];
  final kept = _eventMarksOf[events.zones.value ?? found];
  if (kept != null) return kept;
  final kinds = <int, Set<String>>{};
  final titles = <int, String>{};
  for (final event in found.events) {
    for (final place in event.places) {
      (kinds[place.id] ??= {}).add(event.kind);
      // An epicentre has no name that means something. The latest one comes last.
      if (event.isEarthquake) titles[place.id] = event.title;
    }
  }
  return _eventMarksOf[events.zones.value ?? found] = [
    for (final MapEntry(key: id, value: place) in _eventPlaces(events).entries)
      MapMark(
        id: id,
        label: titles[place.id] ?? place.name,
        point: place.point!,
        // One drawing cannot say that there was both a treaty and an epidemic.
        icon: kinds[place.id]!.length == 1
            ? AppIcons.ofEvent(kinds[place.id]!.single)
            : null,
      ),
  ];
}

final _infrastructureMarksOf = Expando<List<MapMark>>();

List<MapMark> _infrastructureMarks(InfrastructuresController infrastructures) =>
    _infrastructureMarksOf[infrastructures.points] ??= [
      for (final point in infrastructures.points)
        MapMark(
          id: point.id,
          label: formatInfrastructure(point),
          point: point.point,
          icon: AppIcons.ofInfrastructure(infrastructures.kind!.code),
        ),
    ];

/// How the lines of each category are drawn: the first ones stand out.
Map<String, (Color, double)> _lineStyles(
  BuildContext context,
  InfrastructureKind kind,
) {
  final color = MapStyle.of(context).selectedBorder;
  return {
    for (final (index, code) in kind.categories.keys.indexed)
      code: (
        color.withValues(alpha: max(0.4, 1 - index * 0.2)),
        max(0.6, 2 - index * 0.6),
      ),
  };
}

List<MapLine> _lines(
  BuildContext context,
  InfrastructuresController infrastructures,
) {
  if (infrastructures.lines.isEmpty) return const [];
  final styles = _lineStyles(context, infrastructures.kind!);
  return [
    // The first ones are drawn last, above the others.
    for (final code in styles.keys.toList().reversed)
      for (final line in infrastructures.lines)
        if (line.category == code)
          MapLine(
            shape: line.shape,
            color: styles[code]!.$1,
            width: styles[code]!.$2,
            uncertain: !line.certain,
          ),
  ];
}

/// What the lines of the map are.
class _LinesKey extends StatelessWidget {
  const _LinesKey(this.infrastructures);

  final InfrastructuresController infrastructures;

  @override
  Widget build(BuildContext context) {
    final kind = infrastructures.kind!;
    final drawn = {for (final line in infrastructures.lines) line.category};
    final styles = _lineStyles(context, kind);
    return Wrap(
      spacing: 16,
      runSpacing: 4,
      children: [
        for (final MapEntry(key: code, value: name) in kind.categories.entries)
          if (drawn.contains(code))
            Row(
              mainAxisSize: MainAxisSize.min,
              spacing: 6,
              children: [
                Container(
                  width: 20,
                  height: styles[code]!.$2,
                  color: styles[code]!.$1,
                ),
                Text(name),
              ],
            ),
      ],
    );
  }
}

/// The colours of the fights of the six months before and after, and of those of the day.
(Color, Color) _zoneColors(BuildContext context) {
  final color = ThemeTokens.of(context).palette.danger;
  return (color.withValues(alpha: 0.25), color.withValues(alpha: 0.6));
}

List<MapArea> _zones(BuildContext context, EventsController events) {
  final (around, today) = _zoneColors(context);
  final zones = events.zones.value?.zones ?? const <ConflictZone>[];
  return [
    for (final zone in zones) MapArea(shape: zone.shape, color: around),
    for (final zone in zones)
      if (zone.ongoingShape case final shape?)
        MapArea(shape: shape, color: today),
  ];
}

/// A tie, or a choice that did not exist in the whole territory.
const _otherChoice = Color(0xFF8A979E);

/// The credits are always visible, cut on a phone where the page about the map has them whole. The rest leaves the map free on a phone.
class _Legend extends StatelessWidget {
  const _Legend({
    required this.map,
    required this.indicator,
    this.elections,
    this.linked,
    this.linkedTo = '',
    this.counted,
    this.infrastructures,
    this.zones = false,
    this.points = const [],
  });

  final WorldMap map;

  /// What the colours are about. Null if no indicator is published.
  final Indicator? indicator;

  /// What the colours are about instead of an indicator. Null if they are not shown.
  final ElectionsController? elections;

  /// The links that the colours are about, in place of the indicator, and whose they are.
  final LinkGroup? linked;
  final String linkedTo;

  /// What the marks count. Null if there are none.
  final String? counted;

  /// What is drawn with lines or marks. Null if it is something else.
  final InfrastructuresController? infrastructures;

  /// Whether conflict zones are drawn.
  final bool zones;

  /// The sources of the marks.
  final List<String> points;

  @override
  Widget build(BuildContext context) {
    final sources = map.sources.map(shortCitation).join(' ; ');
    final publishers = {
      for (final source in map.figureSources) source.publisher,
    };
    final credits = [
      if (elections case final elections?) ...[
        if (elections.election case final election?)
          if (elections.all.value?.sourceOf(election) case final source?)
            'Résultats : ${source.publisher}',
      ] else if (counted == null &&
          infrastructures == null &&
          linked == null &&
          publishers.isNotEmpty)
        'Chiffres : ${publishers.join(', ')}',
      'Frontières : ${sources.isEmpty ? map.perspective.name : sources}',
      if (points.isNotEmpty)
        '${infrastructures == null ? 'Repères' : 'Infrastructures'} : ${points.map(shortCitation).join(' ; ')}',
    ];
    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= 500;
        return Align(
          alignment: Alignment.bottomLeft,
          child: Surface(
            variant: Variant.glass,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            child: DefaultTextStyle.merge(
              style: const TextStyle(fontSize: 12),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 4,
                children: [
                  if (zones)
                    for (final (color, text) in [
                      (
                        _zoneColors(context).$2,
                        'Combats à cette date, au mois près depuis 1989',
                      ),
                      (
                        _zoneColors(context).$1,
                        'Combats à moins de six mois de cette date',
                      ),
                    ])
                      _Swatch(color, color.withValues(alpha: 1), text),
                  if (counted != null)
                    Text(
                      'Dans chaque cercle, le nombre de $counted. Un dessin vaut 1.',
                    )
                  else if (infrastructures case final shown?) ...[
                    if (shown.lines.isNotEmpty) _LinesKey(shown),
                  ] else if (elections case final elections?)
                    _Leaders(elections, short: !wide)
                  else if (linked case final linked?)
                    _LinksKey(linked, of: linkedTo)
                  else if (indicator case final indicator?)
                    _Scale(indicator: indicator, short: !wide)
                  else if (wide)
                    _Key(map: map),
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    spacing: 4,
                    children: [
                      Flexible(
                        child: wide
                            ? Text(credits.join('. '))
                            : Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  for (final credit in credits)
                                    Text(
                                      credit,
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                ],
                              ),
                      ),
                      ActionButton(
                        label: 'À propos de la carte',
                        icon: Icons.info_outline,
                        iconOnly: true,
                        variant: Variant.plain,
                        size: ControlSize.small,
                        onPressed: () => showModal<void>(
                          context,
                          title: 'À propos de la carte',
                          builder: (_) =>
                              _AboutMap(map: map, indicator: indicator),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

/// What the colours of the figures mean.
class _Scale extends StatelessWidget {
  const _Scale({required this.indicator, this.short = false});

  final Indicator indicator;

  /// Leaves out what the page about the map also says.
  final bool short;

  @override
  Widget build(BuildContext context) {
    final style = MapStyle.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 4,
      children: [
        Text(
          '${indicator.name} (${indicator.unit.label})',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        ScaleLegend(scale: _scaleOf(context, indicator), format: formatShort),
        if (!short) _Swatch(style.land, style.landBorder, 'Aucun chiffre'),
      ],
    );
  }
}

/// Which choices came first on the map, the most frequent ones first.
class _Leaders extends StatelessWidget {
  const _Leaders(this.elections, {this.short = false});

  final ElectionsController elections;
  final bool short;

  @override
  Widget build(BuildContext context) {
    final election = elections.election;
    final leads = elections.leads.value;
    if (election == null) return const Text('Aucune élection à cette date');
    final style = MapStyle.of(context);
    final colours = elections.colours;
    final names = <String, String>{};
    final counts = <String, int>{};
    var ties = 0, others = 0;
    for (final Summary(:leading) in leads?.values ?? const <Summary>[]) {
      if (leading.length > 1) ties++;
      if (leading case [final only]) {
        if (!colours.containsKey(only.code)) {
          others++;
          continue;
        }
        names[only.code] = only.name;
        counts.update(only.code, (count) => count + 1, ifAbsent: () => 1);
      }
    }
    final codes = counts.keys.toList()
      ..sort((a, b) => counts[b]!.compareTo(counts[a]!));
    final most = short ? 3 : 8;
    Widget swatch(Color color, String label) => _Swatch(color, color, label);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 4,
      children: [
        Text(
          'En tête : ${electionTitle(election.name, election.round)}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        if (leads != null && leads.isEmpty)
          const Text('Aucun résultat pour les territoires de cette carte'),
        Wrap(
          spacing: 16,
          runSpacing: 4,
          children: [
            for (final code in codes.take(most))
              swatch(colours[code]!, '${names[code]} (${counts[code]})'),
            if (codes.length > most) Text('et ${codes.length - most} autres'),
            if (ties + others > 0)
              swatch(
                _otherChoice,
                others == 0
                    ? 'Égalité ($ties)'
                    : 'Autre ou égalité (${ties + others})',
              ),
            if (!short) _Swatch(style.land, style.landBorder, 'Aucun résultat'),
          ],
        ),
      ],
    );
  }
}

class _Swatch extends StatelessWidget {
  const _Swatch(this.fill, this.line, this.label);

  final Color fill, line;
  final String label;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    spacing: 6,
    children: [
      Container(
        width: 14,
        height: 14,
        decoration: BoxDecoration(
          color: fill,
          border: Border.all(
            color: line,
            width: MapStyle.of(context).borderWidth,
          ),
        ),
      ),
      Text(label),
    ],
  );
}

/// What the colours and the names of the map mean without figures.
class _Key extends StatelessWidget {
  const _Key({required this.map});

  final WorldMap map;

  @override
  Widget build(BuildContext context) {
    final style = MapStyle.of(context);
    return Wrap(
      spacing: 16,
      runSpacing: 4,
      children: [
        _Swatch(style.open, style.openBorder, 'À ouvrir'),
        _Swatch(style.land, style.landBorder, 'Rien à ouvrir'),
        if (map.territories.any(
          (territory) => territory.names.language != null,
        ))
          const Text('Noms étrangers quand le français manque'),
      ],
    );
  }
}

class _AboutMap extends StatelessWidget {
  const _AboutMap({required this.map, required this.indicator});

  final WorldMap map;
  final Indicator? indicator;

  @override
  Widget build(BuildContext context) {
    final WorldMap(:perspective, :sources) = map;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 12,
      children: [
        Text(
          perspective.name,
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        if (perspective.description.isNotEmpty) Text(perspective.description),
        if (indicator case final indicator?) ...[
          _Scale(indicator: indicator),
          if (indicator.definition.isNotEmpty) Text(indicator.definition),
          const Text('Les couleurs gardent le même sens à toutes les dates.'),
        ] else
          _Key(map: map),
        if (map.figureSources.isNotEmpty)
          const Text('Sources des chiffres à cette date :'),
        for (final source in map.figureSources) ...[
          SelectableText(
            [
              source.publisher,
              source.name,
              if (source.license.isNotEmpty) source.license,
            ].join(', '),
          ),
          SourceLink(source.url),
        ],
        if (sources.isNotEmpty)
          const Text('Sources des frontières à cette date :'),
        for (final source in sources) ...[
          SelectableText(source),
          if (citationLink(source) case final link?)
            ActionButton(
              label: 'Voir la source',
              icon: Icons.open_in_new,
              variant: Variant.tonal,
              size: ControlSize.small,
              onPressed: () => launchUrl(link),
            ),
        ],
      ],
    );
  }
}
