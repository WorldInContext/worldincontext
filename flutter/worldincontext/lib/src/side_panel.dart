import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'breakdown_section.dart';
import 'companies_panel.dart';
import 'emblems_section.dart';
import 'events_panel.dart';
import 'format.dart';
import 'government_section.dart';
import 'links_section.dart';
import 'parts.dart';
import 'laws_view.dart';
import 'politics_view.dart';
import 'works_panel.dart';
import 'world_controller.dart';

/// The public works, the companies or the events if they are shown, the profile that is open, or the list of territories.
class SidePanel extends StatelessWidget {
  const SidePanel({super.key, required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    if (world.works.shown) {
      return WorksPanel(works: world.works, onDay: world.goTo);
    }
    if (world.companies.shown) {
      return CompaniesPanel(companies: world.companies);
    }
    if (world.events.shown) return EventsPanel(events: world.events);
    if (world.openId != null) return _ProfilePanel(world: world);
    final perspectives = world.perspectives;
    if (world.perspective == null && perspectives.value != null) {
      return PerspectivePanel(world: world);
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
        final map => Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: [
            if (world.isFuture) const _Future(),
            _Territories(
              map: map,
              indicator: world.indicatorOf(map.indicator),
              onOpen: world.open,
            ),
          ],
        ),
      },
    );
  }
}

/// The day has not come yet.
class _Future extends StatelessWidget {
  const _Future();

  @override
  Widget build(BuildContext context) => const Notice(
    icon: Icons.update,
    tone: Tone.warning,
    message:
        'Cette date est dans le futur. Les frontières sont celles d’aujourd’hui, '
        'et les chiffres sont des projections ou les derniers connus.',
  );
}

class PerspectivePanel extends StatelessWidget {
  const PerspectivePanel({super.key, required this.world});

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
  const _Territories({
    required this.map,
    required this.indicator,
    required this.onOpen,
  });

  final WorldMap map;

  /// Null if no indicator is published.
  final Indicator? indicator;

  final ValueChanged<Territory> onOpen;

  @override
  Widget build(BuildContext context) {
    // A territory with several possible shapes is listed once.
    String sorted(Territory territory) =>
        foldText(formatNames(territory.names));
    final territories = {
      for (final territory in map.territories) territory.id: territory,
    }.values.toList()..sort((a, b) => sorted(a).compareTo(sorted(b)));
    final gaps = territories
        .where((territory) => territory.figure?.value == null)
        .length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (indicator case final indicator?)
          Padding(
            padding: const EdgeInsets.all(8),
            child: Text(
              '${indicator.name} (${indicator.unit.label}). '
              '${gaps == 0 ? 'Chaque territoire a un chiffre.' : '${formatCount(gaps, 'territoire', 'territoires')} sans chiffre à cette date.'}',
            ),
          ),
        for (final territory in territories)
          ListRow(
            label: formatNames(territory.names),
            detail: _detail(territory),
            leading: Icon(
              territory.hasProfile
                  ? Icons.article_outlined
                  : territory.canOpen
                  ? Icons.account_tree_outlined
                  : Icons.lock_outline,
            ),
            trailing: indicator == null ? null : _figure(territory),
            onTap: territory.canOpen ? () => onOpen(territory) : null,
          ),
      ],
    );
  }

  String? _detail(Territory territory) {
    final details = [
      ?nameLanguageNote(territory.names),
      if (territory.coverage.lastDay != null) 'Chiffre plus ancien',
      if (!territory.hasFigures && territory.openDomains.contains('government'))
        'Dirigeants connus'
      else if (!territory.hasFigures &&
          territory.openDomains.contains('emblems'))
        'Drapeau connu',
    ];
    return details.isEmpty ? null : details.join(' · ');
  }

  Widget _figure(Territory territory) => switch (territory.figure) {
    null => Tag(coverageLabel(territory.coverage.status)),
    MapFigure(value: null, :final status) => Tag(figureStatusLabel(status)),
    MapFigure(:final value?) => Text(
      formatNumber(roundNumber(value, indicator!.decimals)),
      style: const TextStyle(fontWeight: FontWeight.w600),
    ),
  };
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
          if (world.isFuture) const _Future(),
          if (nameLanguageNote(world.openNames) case final note?) Text(note),
          ...emblemsSection(world.emblems, onRetry: world.retry),
          for (final division in world.openDivisions)
            ListRow(
              label: division.name,
              detail: 'Voir sur la carte',
              leading: const Icon(Icons.account_tree_outlined),
              trailing: Tag(formatNumber('${division.territories}')),
              onTap: () => world.enter(division),
            ),
          ...governmentSection(
            world.government,
            api: world.politics,
            day: world.day,
            onRetry: world.retry,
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
          LinksSection(
            links: world.links,
            onOpen: (key) => switch (world.map.value?.territories
                .where((territory) => territory.id == key && territory.canOpen)
                .firstOrNull) {
              null => null,
              final partner => () => world.open(partner),
            },
          ),
          EventsSection(
            // The next territory starts with a short list.
            key: ValueKey(world.openId),
            history: world.history,
            day: world.day,
            onOpen: world.openEvent,
            onRetry: world.retry,
          ),
          if (profile.value != null && !world.isFuture) ...[
            LawsSection(
              api: world.politics,
              territoryId: world.openId!,
              day: world.day,
            ),
            PoliticsSection(
              api: world.politics,
              territoryId: world.openId!,
              day: world.day,
              lastDay: world.period?.last ?? world.today,
              onDay: world.goTo,
            ),
          ],
        ],
      ),
    );
  }

  /// The indicator of the map in full, then the others in a line each.
  List<Widget> _figures(Profile profile) {
    final chosen = world.indicator?.code;
    final others = profile.indicators.where((one) => one.indicator != chosen);
    return [
      for (final one in profile.indicators)
        if (one.indicator == chosen) ..._detailed(one),
      if (others.isNotEmpty)
        const Text(
          'Autres indicateurs',
          style: TextStyle(fontWeight: FontWeight.w700),
        ),
      for (final one in others)
        // One published since the start of the application has no name here yet.
        if (world.indicatorOf(one.indicator) case final indicator?)
          _OtherIndicator(
            indicator: indicator,
            figures: one.totals,
            onTap: () => world.chooseIndicator(indicator),
          ),
    ];
  }

  List<Widget> _detailed(IndicatorFigures found) {
    final figures = found.totals;
    final indicator = world.indicator!;
    return [
      Text(
        indicator.name,
        style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
      ),
      if (indicator.definition.isNotEmpty) Text(indicator.definition),
      if (figures.isEmpty) const Empty('Aucun chiffre publié à cette date.'),
      if (found.lastDay != null && figures.isNotEmpty)
        Notice(
          icon: Icons.history,
          tone: Tone.warning,
          message:
              'Aucun chiffre à cette date. Le dernier connu est plus ancien : '
              '${formatPeriod(figures.first.period)}.',
        ),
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
      if (figures.firstOrNull case final reference?)
        _FigureCard(indicator, reference),
      ...breakdownSection(indicator, found.figures),
      for (final figure in figures.skip(1)) _FigureCard(indicator, figure),
    ];
  }
}

/// The reference of an indicator that is not the one of the map. Choosing it shows the rest.
class _OtherIndicator extends StatelessWidget {
  const _OtherIndicator({
    required this.indicator,
    required this.figures,
    required this.onTap,
  });

  final Indicator indicator;
  final List<Figure> figures;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final figure = figures.firstOrNull;
    return ListRow(
      label: indicator.name,
      detail: figure == null
          ? 'Aucun chiffre à cette date'
          : '${formatPeriod(figure.period)} · ${figure.source.publisher}',
      trailing: figure == null
          ? null
          : ConstrainedBox(
              // A long unit takes several lines: the name keeps its place.
              constraints: const BoxConstraints(maxWidth: 130),
              child: Text(
                _written(indicator, figure),
                textAlign: TextAlign.end,
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
            ),
      onTap: onTap,
    );
  }
}

/// `74,3 ans`, or why there is no figure.
String _written(Indicator indicator, Figure figure) => switch (figure.value) {
  null => figureStatusLabel(figure.status),
  final value =>
    '${formatNumber(roundNumber(value, indicator.decimals))}\u00A0${figure.unit.label}',
};

class _FigureCard extends StatelessWidget {
  const _FigureCard(this.indicator, this.figure);

  final Indicator indicator;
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
          Text('${indicator.name}, ${formatPeriod(period)}'),
          Text(
            _written(indicator, figure),
            style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
          ),
          if (value != null && roundNumber(value, indicator.decimals) != value)
            detail('Valeur publiée : ${formatNumber(value)}'),
          if (value != null && figure.status != 'reported')
            Tag(figureStatusLabel(figure.status), tone: Tone.warning),
          if (!period.certain && !figure.isEarlier)
            const Tag('Période incertaine à cette date', tone: Tone.warning),
          Text(
            figure.population.isEmpty
                ? 'La source ne précise pas ce qui est compté.'
                : figure.population,
          ),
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
