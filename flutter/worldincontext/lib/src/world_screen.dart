import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'config.dart';
import 'format.dart';
import 'side_panel.dart';
import 'world_controller.dart';

class WorldScreen extends StatelessWidget {
  const WorldScreen({super.key, required this.themes, required this.world});

  final ThemeController themes;
  final WorldController world;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: ListenableBuilder(
        listenable: world,
        builder: (context, _) => Column(
          children: [
            _Header(themes: themes),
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

class _Header extends StatelessWidget {
  const _Header({required this.themes});

  final ThemeController themes;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
    child: Row(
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
          onPressed: () => showDialog<void>(
            context: context,
            builder: (context) => _ThemeDialog(themes: themes),
          ),
        ),
      ],
    ),
  );
}

class _ThemeDialog extends StatelessWidget {
  const _ThemeDialog({required this.themes});

  final ThemeController themes;

  @override
  Widget build(BuildContext context) => Dialog(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 460),
      child: Panel(
        title: 'Apparence',
        scrollable: true,
        actions: [
          ActionButton(
            label: 'Fermer',
            icon: Icons.close,
            iconOnly: true,
            variant: Variant.plain,
            tone: Tone.neutral,
            onPressed: () => Navigator.pop(context),
          ),
        ],
        child: ThemeSettingsView(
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
  );
}

class _MapArea extends StatelessWidget {
  const _MapArea({required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    final territories = world.map.value?.territories ?? const <Territory>[];
    final now = DateTime.now();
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
                selectedId: world.openId,
                onSelected: (id) => world.open(
                  territories.firstWhere((territory) => territory.id == id),
                ),
                features: [
                  for (final territory in territories)
                    MapFeature(
                      id: territory.id,
                      label: formatNames(territory.names),
                      shape: territory.shape,
                      enabled: territory.coverage.canOpen,
                      uncertain: !territory.certain,
                    ),
                ],
              ),
              if (world.map.value case final map?)
                Positioned(
                  left: 16,
                  right: 16,
                  bottom: 16,
                  child: _Legend(perspective: map.perspective),
                ),
              if (world.map.loading)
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
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
          child: TimeCursor(
            day: world.day,
            firstYear: firstYear,
            lastDay: DateTime.utc(now.year, now.month, now.day),
            bookmarks: bookmarks,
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

class _Legend extends StatelessWidget {
  const _Legend({required this.perspective});

  final Perspective perspective;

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
    final description = perspective.description;
    return Align(
      alignment: Alignment.bottomLeft,
      child: Surface(
        variant: Variant.glass,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: DefaultTextStyle.merge(
          style: const TextStyle(fontSize: 12),
          child: Wrap(
            spacing: 16,
            runSpacing: 4,
            children: [
              entry(style.open, style.openBorder, 'Fiche à ouvrir'),
              entry(style.land, style.landBorder, 'Sans fiche'),
              Text(
                [
                  'Frontières : ${perspective.name}',
                  if (description.isNotEmpty) description,
                ].join('. '),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
