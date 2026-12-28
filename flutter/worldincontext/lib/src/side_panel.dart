import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'format.dart';
import 'parts.dart';
import 'works_panel.dart';
import 'world_controller.dart';

/// The public works if they are shown, the profile that is open, or the list of territories.
class SidePanel extends StatelessWidget {
  const SidePanel({super.key, required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    if (world.works.shown) {
      return WorksPanel(works: world.works, onDay: world.goTo);
    }
    if (world.openId != null) return _ProfilePanel(world: world);
    final perspectives = world.perspectives;
    if (world.perspective == null && perspectives.value != null) {
      return _PerspectivePanel(world: world);
    }
    final error = perspectives.error ?? world.map.error;
    final inside = world.inside;
    return Panel(
      title: inside == null
          ? 'Territoires au ${formatDay(world.day)}'
          : '${formatNames(inside.names)} au ${formatDay(world.day)}',
      scrollable: true,
      padding: const EdgeInsets.all(8),
      actions: [
        if (inside != null)
          ActionButton(
            label: 'Revenir à la carte précédente',
            icon: Icons.arrow_back,
            iconOnly: true,
            variant: Variant.plain,
            tone: Tone.neutral,
            onPressed: world.leave,
          ),
      ],
      child: switch (world.map.value) {
        _ when error != null => Failure(error: error, onRetry: world.retry),
        null => const Waiting(),
        final map when map.territories.isEmpty => const Empty(
          'Aucun territoire connu à cette date.',
        ),
        final map => _Territories(map: map, onOpen: world.open),
      },
    );
  }
}

class _PerspectivePanel extends StatelessWidget {
  const _PerspectivePanel({required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    final perspectives = world.perspectives.value!;
    return Panel(
      title: 'Choisir un point de vue',
      scrollable: true,
      child: perspectives.isEmpty
          ? const Empty('Aucune carte n’est publiée.')
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Le tracé des frontières dépend du point de vue.'),
                for (final perspective in perspectives)
                  ListRow(
                    label: perspective.name,
                    detail: perspective.description.isEmpty
                        ? null
                        : perspective.description,
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => world.choosePerspective(perspective),
                  ),
              ],
            ),
    );
  }
}

class _Territories extends StatelessWidget {
  const _Territories({required this.map, required this.onOpen});

  final WorldMap map;
  final ValueChanged<Territory> onOpen;

  @override
  Widget build(BuildContext context) {
    // A territory with several possible shapes is listed once.
    String sorted(Territory territory) =>
        foldText(formatNames(territory.names));
    final territories = {
      for (final territory in map.territories) territory.id: territory,
    }.values.toList()..sort((a, b) => sorted(a).compareTo(sorted(b)));
    return Column(
      children: [
        for (final territory in territories)
          ListRow(
            label: formatNames(territory.names),
            detail: nameLanguageNote(territory.names),
            leading: Icon(
              territory.coverage.canOpen
                  ? Icons.article_outlined
                  : territory.canOpen
                  ? Icons.account_tree_outlined
                  : Icons.lock_outline,
            ),
            trailing: Tag(
              territory.coverage.lastDay != null
                  ? 'Plus ancien'
                  : territory.canOpen && !territory.coverage.canOpen
                  ? 'À explorer'
                  : coverageLabel(territory.coverage.status),
              tone: territory.canOpen ? Tone.success : Tone.neutral,
            ),
            onTap: territory.canOpen ? () => onOpen(territory) : null,
          ),
      ],
    );
  }
}

class _ProfilePanel extends StatelessWidget {
  const _ProfilePanel({required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    final profile = world.profile;
    return Panel(
      title: formatNames(world.openNames),
      scrollable: true,
      actions: [
        ActionButton(
          label: 'Revenir à la liste',
          icon: Icons.close,
          iconOnly: true,
          variant: Variant.plain,
          tone: Tone.neutral,
          onPressed: world.close,
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text('Au ${formatDay(world.day)}'),
          if (nameLanguageNote(world.openNames) case final note?) Text(note),
          for (final division in world.openDivisions)
            ListRow(
              label: division.name,
              detail: 'Voir sur la carte',
              leading: const Icon(Icons.account_tree_outlined),
              trailing: Tag(formatNumber('${division.territories}')),
              onTap: () => world.enter(division),
            ),
          if (profile.error case ApiErrorResponse(code: 'profile_unavailable')
              when world.openDivisions.isNotEmpty)
            const Empty('Aucun chiffre publié à cette date.')
          else if (profile.error case final error?)
            Failure(error: error, onRetry: world.retry)
          else if (profile.value case final profile?)
            ..._figures(profile)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _figures(Profile profile) => [
    if (profile.coverage.lastDay != null && profile.figures.isNotEmpty)
      Notice(
        icon: Icons.history,
        tone: Tone.warning,
        message:
            'Aucun chiffre à cette date. Le dernier connu est plus ancien : '
            '${formatPeriod(profile.figures.first.period)}.',
      ),
    ..._cards(profile.figures),
  ];

  List<Widget> _cards(List<Figure> figures) => [
    if (figures.isEmpty) const Empty('Aucun chiffre publié à cette date.'),
    if (figures.isNotEmpty &&
        !figures.any((figure) => figure.source.isOfficial))
      const Notice(
        icon: Icons.info_outline,
        message:
            'Aucun chiffre d’une source officielle du pays à cette date. '
            'La référence affichée vient d’une autre source.',
      ),
    if (figures.length > 1)
      const Notice(
        icon: Icons.info_outline,
        message:
            'Ces chiffres viennent de séries différentes. Ils ne mesurent pas toujours '
            'la même chose : ne les additionnez pas.',
      ),
    for (final figure in figures) _FigureCard(figure),
  ];
}

class _FigureCard extends StatelessWidget {
  const _FigureCard(this.figure);

  final Figure figure;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    final Figure(:value, :source, :period) = figure;
    Widget detail(String text) =>
        Text(text, style: TextStyle(fontSize: 12, color: muted));
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Tag(
            '${roleLabel(figure.role)} · ${authorityLabel(source.authority)}',
            tone: source.isOfficial ? Tone.success : Tone.neutral,
          ),
          Text('${indicatorLabel(figure.indicator)}, ${formatPeriod(period)}'),
          Text(
            value == null
                ? figureStatusLabel(figure.status)
                : '${formatNumber(value)} ${unitLabel(figure.unit)}',
            style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
          ),
          if (value != null && figure.status != 'reported')
            Tag(figureStatusLabel(figure.status), tone: Tone.warning),
          if (!period.certain && !figure.isEarlier)
            const Tag('Période incertaine à cette date', tone: Tone.warning),
          Text(
            figure.population.isEmpty
                ? 'La source ne précise pas qui est compté.'
                : figure.population,
          ),
          for (final MapEntry(:key, :value) in figure.dimensions.entries)
            detail('$key : $value'),
          const Divider(),
          Text(
            'Source : ${source.publisher}',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          detail(source.name),
          if (figure.publishedOn case final day?)
            detail('Publié le ${formatDay(day)}'),
          if (figure.method case final method?) detail('Méthode : $method'),
          detail(
            source.license.isEmpty
                ? 'Licence non renseignée'
                : 'Licence : ${source.license}',
          ),
          SourceLink(source.url),
        ],
      ),
    );
  }
}
