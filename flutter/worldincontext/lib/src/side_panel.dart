import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
import 'politics_view.dart';
import 'world_controller.dart';

/// The profile that is open, or the list of territories.
class SidePanel extends StatelessWidget {
  const SidePanel({super.key, required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    if (world.openId != null) return _ProfilePanel(world: world);
    final perspectives = world.perspectives;
    if (world.perspective == null && perspectives.value != null) {
      return _PerspectivePanel(world: world);
    }
    final error = perspectives.error ?? world.map.error;
    return Panel(
      title: 'Territoires au ${formatDay(world.day)}',
      scrollable: true,
      padding: const EdgeInsets.all(8),
      child: switch (world.map.value) {
        _ when error != null => _Failure(error: error, onRetry: world.retry),
        null => const _Waiting(),
        final map when map.territories.isEmpty => const _Empty(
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
          ? const _Empty('Aucune carte n’est publiée.')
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
                  : Icons.lock_outline,
            ),
            trailing: Tag(
              territory.coverage.lastDay == null
                  ? coverageLabel(territory.coverage.status)
                  : 'Plus ancien',
              tone: territory.coverage.canOpen ? Tone.success : Tone.neutral,
            ),
            onTap: territory.coverage.canOpen ? () => onOpen(territory) : null,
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
          if (profile.error case final error?)
            _Failure(error: error, onRetry: world.retry)
          else if (profile.value case final profile?)
            ..._figures(profile)
          else
            const _Waiting(),
          if (profile.value != null)
            PoliticsSection(
              api: world.politics,
              territoryId: world.openId!,
              day: world.day,
              lastDay: world.period?.last ?? world.today,
              onDay: world.goTo,
            ),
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
    if (figures.isEmpty) const _Empty('Aucun chiffre publié à cette date.'),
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
    final link = Uri.tryParse(source.url);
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
          if (!period.certain)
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
          // The address comes from data: only open web pages.
          if (link != null && (link.isScheme('https') || link.isScheme('http')))
            ActionButton(
              label: 'Voir la source',
              icon: Icons.open_in_new,
              variant: Variant.tonal,
              size: ControlSize.small,
              onPressed: () => launchUrl(link),
            ),
        ],
      ),
    );
  }
}

class _Failure extends StatelessWidget {
  const _Failure({required this.error, required this.onRetry});

  final ApiException error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    if (error case ApiErrorResponse(code: 'profile_unavailable')) {
      return const Notice(
        icon: Icons.event_busy,
        title: 'Pas de fiche à cette date',
        message: 'Choisissez une autre date.',
      );
    }
    return Notice(
      icon: Icons.error_outline,
      tone: Tone.danger,
      title: 'Chargement impossible',
      message: switch (error) {
        ApiUnreachable() => 'Le serveur ne répond pas.',
        ApiInvalidAnswer() => 'La réponse du serveur n’est pas comprise. L’application est peut-être à mettre à jour.',
        ApiErrorResponse(:final code) => 'Le serveur a refusé ($code).',
        ApiCancelled() => 'La demande a été annulée.',
      },
      action: ActionButton(
        label: 'Réessayer',
        variant: Variant.outlined,
        tone: Tone.danger,
        size: ControlSize.small,
        onPressed: onRetry,
      ),
    );
  }
}

class _Waiting extends StatelessWidget {
  const _Waiting();

  @override
  Widget build(BuildContext context) => const Center(
    child: Padding(
      padding: EdgeInsets.all(24),
      child: CircularProgressIndicator(semanticsLabel: 'Chargement'),
    ),
  );
}

class _Empty extends StatelessWidget {
  const _Empty(this.message);

  final String message;

  @override
  Widget build(BuildContext context) =>
      Padding(padding: const EdgeInsets.all(8), child: Text(message));
}
