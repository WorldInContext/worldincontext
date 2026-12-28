import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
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
                      uncertain: !territory.certain,
                    ),
                ],
              ),
              // Before, the panel asks for a perspective.
              if (world.perspective != null)
                Positioned(
                  left: 16,
                  top: 16,
                  child: Semantics(
                    toggled: works.shown,
                    child: ActionButton(
                      label: 'Travaux publics',
                      icon: Icons.construction,
                      variant: works.shown ? Variant.filled : Variant.glass,
                      tone: works.shown ? Tone.primary : Tone.neutral,
                      onPressed: works.toggle,
                    ),
                  ),
                ),
              if (world.map.value case final map?)
                Positioned(
                  left: 16,
                  right: 16,
                  bottom: 16,
                  child: _Legend(
                    map: map,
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

/// The credit of the borders is always visible. The rest leaves the map free on a phone.
class _Legend extends StatelessWidget {
  const _Legend({required this.map, this.points});

  final WorldMap map;

  /// The sources of the marks of the public works. Null if they are not shown.
  final List<String>? points;

  @override
  Widget build(BuildContext context) {
    final sources = map.sources.map(shortCitation).join(' ; ');
    return LayoutBuilder(
      builder: (context, constraints) => Align(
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
                else if (constraints.maxWidth >= 500)
                  _Key(map: map),
                Row(
                  mainAxisSize: MainAxisSize.min,
                  spacing: 4,
                  children: [
                    Flexible(
                      child: Text(
                        'Frontières : '
                        '${sources.isEmpty ? map.perspective.name : sources}'
                        '${points == null || points!.isEmpty ? '' : '. Repères : ${points!.map(shortCitation).join(' ; ')}'}',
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
                        builder: (_) => _AboutMap(map: map),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// What the colours and the names of the map mean.
class _Key extends StatelessWidget {
  const _Key({required this.map});

  final WorldMap map;

  @override
  Widget build(BuildContext context) {
    final style = MapStyle.of(context);
    Widget entry(Color fill, Color line, String label) => Row(
      mainAxisSize: MainAxisSize.min,
      spacing: 6,
      children: [
        Container(
          width: 14,
          height: 14,
          decoration: BoxDecoration(
            color: fill,
            border: Border.all(color: line, width: style.borderWidth),
          ),
        ),
        Text(label),
      ],
    );
    return Wrap(
      spacing: 16,
      runSpacing: 4,
      children: [
        entry(style.open, style.openBorder, 'À ouvrir'),
        entry(style.land, style.landBorder, 'Rien à ouvrir'),
        if (map.territories.any(
          (territory) => territory.names.language != null,
        ))
          const Text('Noms étrangers quand le français manque'),
      ],
    );
  }
}

class _AboutMap extends StatelessWidget {
  const _AboutMap({required this.map});

  final WorldMap map;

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
        _Key(map: map),
        if (sources.isNotEmpty) const Text('Sources à cette date :'),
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
