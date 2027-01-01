import 'dart:math';

import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
import 'freshness.dart';
import 'layers.dart';
import 'lines.dart';
import 'links_api.dart';
import 'networks/infrastructures_api.dart';
import 'networks/infrastructures_controller.dart';
import 'parts.dart';
import 'politics/elections_api.dart';
import 'politics/elections_controller.dart';
import 'world_controller.dart';

/// The credits are always visible, cut on a phone where the page about the map has them whole. The
/// rest leaves the map free on a phone.
class Legend extends StatelessWidget {
  const Legend({super.key, required this.world, required this.map});

  final WorldController world;
  final WorldMap map;

  @override
  Widget build(BuildContext context) {
    final elections = world.elections.shown ? world.elections : null;
    final linked = elections == null ? world.links.drawn : null;
    // Those of the map that is shown, until the one of another indicator arrives.
    final indicator = world.showsIndicator
        ? world.indicatorOf(map.indicator)
        : null;
    final layers = world.layers;
    final marked = [
      for (final layer in layers)
        if (layer.marks.isNotEmpty) layer,
    ];
    final lined = [
      for (final layer in layers)
        if (layer is InfrastructuresLayer && layer.controller.lines.isNotEmpty)
          layer,
    ];
    final zones = layers.any(
      (layer) => layer is EventsLayer && layer.zones.isNotEmpty,
    );
    final publishers = {
      for (final source in map.figureSources) source.publisher,
    };
    final borders = map.sources.map(shortCitation).join(' ; ');
    final credits = [
      if (elections != null) ...[
        if (elections.election case final election?)
          if (elections.all.value?.sourceOf(election) case final source?)
            'Résultats : ${source.publisher}',
      ] else if (linked == null && indicator != null && publishers.isNotEmpty)
        'Chiffres : ${publishers.join(', ')}',
      'Frontières : ${borders.isEmpty ? map.perspective.name : borders}',
      for (final layer in layers)
        if (layer.credits.isNotEmpty)
          '${layer.topic.name} : ${[for (final credit in layer.credits) shortCitation(credit.text)].join(' ; ')}',
    ];
    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= 500;
        return Align(
          alignment: Alignment.bottomLeft,
          // Opaque: the small texts must be read on any colour of the map.
          child: Surface(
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
                        zoneColors(context).$2,
                        'Combats à cette date, au mois près depuis 1989',
                      ),
                      (
                        zoneColors(context).$1,
                        'Combats à moins de six mois de cette date',
                      ),
                    ])
                      _Swatch(color, color.withValues(alpha: 1), text),
                  for (final layer in lined) _LinesKey(layer.controller),
                  if (marked case [final only])
                    Text(
                      'Dans chaque cercle, le nombre de ${only.counted}. Un dessin vaut 1.',
                    )
                  else if (marked.isNotEmpty) ...[
                    _MarksKey(marked),
                    if (wide)
                      const Text(
                        'Un cercle à plusieurs couleurs réunit plusieurs sujets. Un dessin vaut 1.',
                      ),
                  ],
                  if (elections != null)
                    _Leaders(elections, short: !wide)
                  else if (linked != null)
                    _LinksKey(
                      linked,
                      of:
                          world.links.party?.name ??
                          formatNames(world.openNames),
                    )
                  else if (indicator != null)
                    _Scale(
                      indicator: indicator,
                      short: !wide || layers.isNotEmpty,
                    )
                  else if (wide && layers.isEmpty)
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
                          builder: (_) => _AboutMap(
                            map: map,
                            indicator: indicator,
                            layers: layers,
                          ),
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

/// The colour of the marks of each subject.
class _MarksKey extends StatelessWidget {
  const _MarksKey(this.layers);

  final List<Layer> layers;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 16,
    runSpacing: 4,
    children: [
      for (final layer in layers)
        Row(
          mainAxisSize: MainAxisSize.min,
          spacing: 6,
          children: [
            Container(
              width: 18,
              height: 18,
              decoration: BoxDecoration(
                color: layer.topic.line.color,
                shape: BoxShape.circle,
              ),
              child: Icon(
                layer.topic.icon,
                size: 12,
                color: blackOrWhiteOn([layer.topic.line.color]),
              ),
            ),
            Text(layer.topic.name),
          ],
        ),
    ],
  );
}

/// How the lines of each category of [kind] are drawn: the first ones stand out.
Map<String, (Color, double)> lineStyles(
  BuildContext context,
  InfrastructureKind kind,
) {
  final color = readableOn(
    [MapStyle.of(context).land],
    switch (kind.code) {
      'railways' => const Color(0xFF7C2D12),
      'submarine-cables' => const Color(0xFF0F766E),
      _ => Line.networks.color,
    },
    minimum: 3,
  );
  return {
    for (final (index, code) in kind.categories.keys.indexed)
      code: (
        color.withValues(alpha: max(0.4, 1 - index * 0.2)),
        max(0.6, 2 - index * 0.6),
      ),
  };
}

/// What the lines of the map are.
class _LinesKey extends StatelessWidget {
  const _LinesKey(this.infrastructures);

  final InfrastructuresController infrastructures;

  @override
  Widget build(BuildContext context) {
    final kind = infrastructures.kind!;
    final drawn = {for (final line in infrastructures.lines) line.category};
    final styles = lineStyles(context, kind);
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
(Color, Color) zoneColors(BuildContext context) {
  final color = ThemeTokens.of(context).palette.danger;
  return (color.withValues(alpha: 0.25), color.withValues(alpha: 0.6));
}

/// A tie, or a choice that did not exist in the whole territory.
const otherChoice = Color(0xFF8A979E);

ColorScale scaleOf(BuildContext context, Indicator indicator) => ColorScale(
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
Map<String, Color> partnersOf(BuildContext context, LinkGroup group) {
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
        style: bold,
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
        Text('${indicator.name} (${indicator.unit.label})', style: bold),
        ScaleLegend(scale: scaleOf(context, indicator), format: formatShort),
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
          style: bold,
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
                otherChoice,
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
      Flexible(child: Text(label)),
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
  const _AboutMap({
    required this.map,
    required this.indicator,
    required this.layers,
  });

  final WorldMap map;
  final Indicator? indicator;
  final List<Layer> layers;

  @override
  Widget build(BuildContext context) {
    final WorldMap(:perspective, :sources) = map;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 12,
      children: [
        Text(perspective.name, style: bold),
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
          FreshnessNote(source.code, topic: indicator?.topic),
          SourceLink(source.url),
        ],
        if (sources.isNotEmpty)
          const Text('Sources des frontières à cette date :'),
        for (final source in sources) ..._credit((text: source, source: null)),
        for (final layer in layers)
          if (layer.credits.isNotEmpty) ...[
            Text('Sources des repères « ${layer.topic.name} » :'),
            for (final credit in layer.credits) ..._credit(credit),
          ],
      ],
    );
  }

  List<Widget> _credit(Credit credit) => [
    SelectableText(credit.text),
    if (credit.source case final code?)
      FreshnessNote(code)
    else
      CitationFreshness(credit.text),
    if (citationLink(credit.text) case final link?)
      ActionButton(
        label: 'Voir la source',
        icon: Icons.open_in_new,
        variant: Variant.tonal,
        size: ControlSize.small,
        onPressed: () => launchUrl(link),
      ),
  ];
}
