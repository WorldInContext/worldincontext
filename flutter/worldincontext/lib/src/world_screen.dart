import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'culture/front_view.dart';
import 'format.dart';
import 'icons.dart';
import 'lines_view.dart';
import 'map_view.dart';
import 'parts.dart';
import 'politics/hemicycle_view.dart';
import 'politics/network_view.dart';
import 'progress_view.dart';
import 'race_view.dart';
import 'side_panel.dart';
import 'world_controller.dart';

class WorldScreen extends StatelessWidget {
  const WorldScreen({
    super.key,
    required this.themes,
    required this.world,
    this.onSignOut,
    this.onEmail,
    this.onSecondFactor,
  });

  final ThemeController themes;
  final WorldController world;

  /// Null when there is no user.
  final VoidCallback? onSignOut;

  /// Adds an address to the account. Null if the API sends no e-mail.
  final VoidCallback? onEmail;

  /// Opens the settings of the second factor. Null if the API cannot check one.
  final VoidCallback? onSecondFactor;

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
              onEmail: onEmail,
              onSecondFactor: onSecondFactor,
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
                  label: 'Course',
                  icon: Icons.leaderboard_outlined,
                  shown: world.race.shown,
                  onPressed: world.showRace,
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
              child: LayoutBuilder(
                builder: (context, constraints) =>
                    // The map needs the width before the names do.
                    constraints.maxWidth >= 1200
                    ? Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          LinesBar(world: world, vertical: true),
                          Expanded(child: _content()),
                        ],
                      )
                    : Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          LinesBar(world: world),
                          Expanded(child: _content()),
                        ],
                      ),
              ),
            ),
          ],
        ),
      ),
    ),
  );

  Widget _content() => world.front.shown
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
          onRace: (territoryId) => world.showRace(follow: territoryId),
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
          main: MapView(
            world: world,
            // Without borders there is nothing to choose.
            cursor: switch (world.period) {
              final days? => DayCursor(world: world, days: days),
              null => const SizedBox.shrink(),
            },
          ),
          side: Padding(
            padding: const EdgeInsets.all(12),
            child: SidePanel(world: world),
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
    this.onEmail,
    this.onSecondFactor,
    this.views = const [],
  });

  final ThemeController themes;
  final VoidCallback? onSignOut, onEmail, onSecondFactor;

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
        if (onEmail != null)
          ActionButton(
            label: 'Ajouter mon adresse e-mail',
            icon: Icons.alternate_email,
            iconOnly: true,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: onEmail,
          ),
        if (onSecondFactor != null)
          ActionButton(
            label: 'Double authentification',
            icon: Icons.shield_outlined,
            iconOnly: true,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: onSecondFactor,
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
