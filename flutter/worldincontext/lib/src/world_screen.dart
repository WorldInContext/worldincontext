import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'culture/front_view.dart';
import 'format.dart';
import 'icons.dart';
import 'languages.dart';
import 'lines_view.dart';
import 'map_view.dart';
import 'parts.dart';
import 'politics/hemicycle_view.dart';
import 'politics/network_view.dart';
import 'progress_view.dart';
import 'race_view.dart';
import 'search_window.dart';
import 'sharing.dart';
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
              onSearch: () => openSearch(context, world),
              views: [
                ShownButton(
                  label: texts.viewMap,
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
                  label: texts.viewRace,
                  icon: Icons.leaderboard_outlined,
                  shown: world.race.shown,
                  onPressed: world.showRace,
                ),
                ShownButton(
                  label: texts.viewProgress,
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

  Widget _content() {
    if (world.front.shown) {
      return FrontView(
        front: world.front,
        indicators: world.indicators,
        cursor: DayCursor(world: world, days: world.days),
        onBallot: world.openBallot,
        onEvent: (event) {
          world
            ..showMap()
            ..openEvent(event);
        },
        onRace: (territoryId) => world.showRace(follow: territoryId),
      );
    }
    if (world.progress.shown) {
      return world.progress.perspective == null
          ? _withoutCountries(world)
          : ProgressView(progress: world.progress);
    }
    if (world.race.shown) {
      // The race needs a map, that says which countries exist.
      return world.race.at == null
          ? _withoutCountries(world)
          : RaceView(
              race: world.race,
              indicators: world.racing,
              mapOf: world.mapOf,
            );
    }
    if (world.hemicycle.shown) {
      return HemicycleView(
        hemicycle: world.hemicycle,
        api: world.politics,
        cursor: DayCursor(world: world, days: world.days),
        onDay: world.goTo,
      );
    }
    if (world.network.shown) {
      return NetworkView(
        network: world.network,
        api: world.politics,
        cursor: DayCursor(world: world, days: world.days),
      );
    }
    return SplitLayout(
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
}

/// While it is not known which countries exist.
Widget _withoutCountries(WorldController world) {
  final error = world.error;
  return error != null
      ? Failure(error: error, onRetry: world.retry)
      : world.perspective == null && world.perspectives != null
      ? Padding(
          padding: const EdgeInsets.all(12),
          child: PerspectivePanel(world: world),
        )
      : world.map.value != null
      ? Empty(texts.noBorders)
      : const Waiting();
}

class AppHeader extends StatelessWidget {
  const AppHeader({
    super.key,
    required this.themes,
    this.onSignOut,
    this.onEmail,
    this.onSecondFactor,
    this.onSearch,
    this.views = const [],
  });

  final ThemeController themes;
  final VoidCallback? onSignOut, onEmail, onSecondFactor;

  /// Opens the general search. Null before the user can see anything.
  final VoidCallback? onSearch;

  /// The ways to look at the data. On a phone, they take the place of the title.
  final List<ShownButton> views;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) =>
        _row(context, phone: constraints.maxWidth < 600),
  );

  static const _title = Text(
    'WorldInContext',
    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
  );

  Widget _row(BuildContext context, {required bool phone}) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
    child: Row(
      spacing: 8,
      children: [
        if (!phone || views.isEmpty) const Icon(AppIcons.logo),
        if (views.isEmpty)
          const Expanded(child: _title)
        else ...[
          if (!phone) ...const [_title, SizedBox(width: 8)],
          Expanded(
            child: ButtonStrip(
              children: [
                for (final view in views)
                  // Without icons, a phone shows that there is one more on the right.
                  if (phone)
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
        if (onSearch != null)
          ActionButton(
            label: texts.search,
            icon: Icons.search,
            iconOnly: phone,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: onSearch,
          ),
        if (views.isNotEmpty)
          ShareButton(iconOnly: phone, variant: Variant.outlined),
        ActionButton(
          label: texts.appearance,
          icon: Icons.palette_outlined,
          iconOnly: phone,
          variant: Variant.outlined,
          tone: Tone.neutral,
          onPressed: () => showModal<void>(
            context,
            title: texts.appearance,
            maxWidth: 460,
            builder: (_) => ThemeSettingsView(
              controller: themes,
              labels: ThemeSettingsLabels(
                system: texts.appearanceSystem,
                light: texts.appearanceLight,
                dark: texts.appearanceDark,
                primary: texts.appearancePrimary,
                secondary: texts.appearanceSecondary,
                radius: texts.appearanceRadius,
                borderWidth: texts.appearanceBorders,
                reset: texts.appearanceReset,
                themes: {
                  WorkspaceThemes.sepia.id: texts.themeSepia,
                  WorkspaceThemes.mono.id: texts.themeContrast,
                },
              ),
            ),
          ),
        ),
        LanguageButton(iconOnly: phone),
        if (onEmail != null)
          ActionButton(
            label: texts.addMyEmail,
            icon: Icons.alternate_email,
            iconOnly: true,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: onEmail,
          ),
        if (onSecondFactor != null)
          ActionButton(
            label: texts.secondFactor,
            icon: Icons.shield_outlined,
            iconOnly: true,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: onSecondFactor,
          ),
        if (onSignOut != null)
          ActionButton(
            label: texts.signOut,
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

/// Opens the choice of the language. Nothing if there is only one.
class LanguageButton extends StatelessWidget {
  const LanguageButton({super.key, required this.iconOnly});

  final bool iconOnly;

  @override
  Widget build(BuildContext context) {
    final languages = LanguageScope.of(context);
    if (languages.offered.length < 2) return const SizedBox.shrink();
    return ActionButton(
      // Also in English, for those who do not read the language of the application.
      label: iconOnly ? '${texts.language} (language)' : language.label,
      icon: Icons.translate,
      iconOnly: iconOnly,
      variant: Variant.outlined,
      tone: Tone.neutral,
      onPressed: () => showModal<void>(
        context,
        title: texts.language,
        maxWidth: 320,
        builder: (context) => Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final choice in languages.offered)
              ListRow(
                label: choice.label,
                selected: choice == language,
                onTap: () {
                  Navigator.pop(context);
                  languages.choose(choice);
                },
              ),
          ],
        ),
      ),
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
      labels: TimeCursorLabels(
        year: texts.cursorYear,
        previousYear: texts.cursorPreviousYear,
        nextYear: texts.cursorNextYear,
        chooseDay: texts.cursorChooseDay,
      ),
    ),
  );
}
