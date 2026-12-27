import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
import 'parts.dart';
import 'side_panel.dart';
import 'works_controller.dart';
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
            AppHeader(themes: themes, onSignOut: onSignOut),
            Expanded(
              child: SplitLayout(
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

class AppHeader extends StatelessWidget {
  const AppHeader({super.key, required this.themes, this.onSignOut});

  final ThemeController themes;
  final VoidCallback? onSignOut;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
    child: Row(
      spacing: 8,
      children: [
        const Expanded(
          child: Text(
            'WorldInContext',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
          ),
        ),
        ActionButton(
          label: 'Apparence',
          icon: Icons.palette_outlined,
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
    final works = world.works;
    // Those of the map that is shown, until the one of another indicator arrives.
    final indicator = world.indicatorOf(world.map.value?.indicator);
    final scale = indicator == null || works.shown
        ? null
        : _scaleOf(context, indicator);
    final land = MapStyle.of(context).land;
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
                // The panel is about the works: the territories are only a background.
                selectedId: works.shown ? null : world.openId,
                marks: works.shown ? _marks(works) : const [],
                selectedMarkId: works.open?.id.toString(),
                onMarkSelected: (id) => works.openPlace(
                  works.places.value!.places.firstWhere(
                    (place) => '${place.id}' == id,
                  ),
                ),
                onSelected: (id) => world.open(
                  territories.firstWhere((territory) => territory.id == id),
                ),
                features: [
                  for (final territory in territories)
                    MapFeature(
                      id: territory.id,
                      label: formatNames(territory.names),
                      shape: territory.shape,
                      enabled: !works.shown && territory.canOpen,
                      color: switch (territory.figure?.value) {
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
                  child: Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      if (world.indicator case final chosen?
                          when !works.shown &&
                              world.indicators.value!.length > 1)
                        ActionButton(
                          label: chosen.name,
                          icon: Icons.bar_chart,
                          variant: Variant.glass,
                          tone: Tone.neutral,
                          onPressed: () => showModal<void>(
                            context,
                            title: 'Choisir un indicateur',
                            maxWidth: 460,
                            builder: (_) => _IndicatorChoice(world: world),
                          ),
                        ),
                      Semantics(
                        toggled: works.shown,
                        child: ActionButton(
                          label: 'Travaux publics',
                          icon: Icons.construction,
                          variant: works.shown ? Variant.filled : Variant.glass,
                          tone: works.shown ? Tone.primary : Tone.neutral,
                          onPressed: works.toggle,
                        ),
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
                    indicator: indicator,
                    points: works.shown
                        ? works.places.value?.pointSources ?? const []
                        : null,
                  ),
                ),
              if (world.map.loading || works.shown && works.places.loading)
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
        if (world.period case (:final first, :final last))
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
            child: TimeCursor(
              day: world.day,
              firstDay: first,
              lastDay: last,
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
          ),
      ],
    );
  }
}

ColorScale _scaleOf(BuildContext context, Indicator indicator) => ColorScale(
  ThemeTokens.of(context).palette,
  limits: indicator.limits,
  high: indicator.high,
  low: indicator.low,
);

/// Every indicator, with a search when there are many.
class _IndicatorChoice extends StatefulWidget {
  const _IndicatorChoice({required this.world});

  final WorldController world;

  @override
  State<_IndicatorChoice> createState() => _IndicatorChoiceState();
}

class _IndicatorChoiceState extends State<_IndicatorChoice> {
  String _search = '';

  @override
  Widget build(BuildContext context) {
    final indicators = widget.world.indicators.value ?? const [];
    final found = indicators.where(
      (one) => foldText(one.name).contains(foldText(_search.trim())),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (indicators.length > 8)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: InputField(
              label: 'Rechercher',
              value: _search,
              onChanged: (text) => setState(() => _search = text ?? ''),
            ),
          ),
        if (found.isEmpty) const Text('Aucun indicateur de ce nom.'),
        for (final indicator in found)
          ListRow(
            label: '${indicator.name} (${indicator.unit.label})',
            detail: indicator.definition.isEmpty ? null : indicator.definition,
            selected: indicator.code == widget.world.indicator?.code,
            onTap: () {
              Navigator.pop(context);
              widget.world.chooseIndicator(indicator);
            },
          ),
      ],
    );
  }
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
        ),
  ];
}

/// The credits are always visible, cut on a phone where the page about the map has them whole. The rest leaves the map free on a phone.
class _Legend extends StatelessWidget {
  const _Legend({required this.map, required this.indicator, this.points});

  final WorldMap map;

  /// What the colours are about. Null if no indicator is published.
  final Indicator? indicator;

  /// The sources of the marks of the public works. Null if they are not shown.
  final List<String>? points;

  @override
  Widget build(BuildContext context) {
    final sources = map.sources.map(shortCitation).join(' ; ');
    final publishers = {
      for (final source in map.figureSources) source.publisher,
    };
    final credits = [
      if (points == null && publishers.isNotEmpty)
        'Chiffres : ${publishers.join(', ')}',
      'Frontières : ${sources.isEmpty ? map.perspective.name : sources}',
      if (points case final points? when points.isNotEmpty)
        'Repères : ${points.map(shortCitation).join(' ; ')}',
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
                  if (points != null)
                    const Text('Dans chaque cercle, le nombre de projets.')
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
        _Swatch(style.open, style.openBorder, 'Fiche à ouvrir'),
        _Swatch(style.land, style.landBorder, 'Sans fiche'),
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
