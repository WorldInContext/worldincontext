import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../breakdown_section.dart';
import '../format.dart';
import 'infrastructures_api.dart';
import '../parts.dart';

/// What is counted in an airport or a station: the figure of the day, its parts, and how it
/// changed year after year.
class TrafficSection extends StatelessWidget {
  const TrafficSection(this.traffic, {super.key, required this.day});

  final Traffic traffic;
  final DateTime day;

  @override
  Widget build(BuildContext context) {
    final Traffic(:indicator, :figures, :years) = traffic;
    final known = figures.where((figure) => figure.value != null);
    final total = known
        .where((figure) => figure.dimensions.isEmpty)
        .firstOrNull;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        const Divider(),
        Semantics(header: true, child: Text(indicator.name, style: bold)),
        if (total != null)
          SelectableText(
            '${formatFigure(total.value!, total.unit, indicator.decimals)}, ${formatPeriod(total.period)}'
            '${total.status == 'estimated' ? ' (estimation)' : ''}',
          ),
        for (final dimension in indicator.dimensions)
          ..._parts(dimension, known),
        if (traffic.lastDay != null)
          const Muted('Dernier chiffre connu : rien de plus récent.'),
        if (years.length > 1) _Years(years, indicator: indicator, day: day),
        if (indicator.definition.isNotEmpty) Muted(indicator.definition),
        if (known.firstOrNull case final figure?)
          SourceCard(figure.source, showsAuthority: true),
      ],
    );
  }

  List<Widget> _parts(Dimension dimension, Iterable<Figure> figures) {
    final parts = largestFirst(
      figures.where((one) => one.dimensions.containsKey(dimension.code)),
    );
    if (parts.isEmpty) return const [];
    return [
      Text('${dimension.name}, ${formatPeriod(parts.first.period)}'),
      ...shareBars(parts, dimension, traffic.indicator.decimals),
    ];
  }
}

/// One bar a year. A missing year leaves its place empty.
class _Years extends StatelessWidget {
  const _Years(this.years, {required this.indicator, required this.day});

  final List<TrafficYear> years;
  final Indicator indicator;
  final DateTime day;

  static const _height = 96.0;

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    final small = mutedStyle(context);
    final byYear = {for (final one in years) one.year: one};
    final first = years.first.year;
    final last = years.last.year;
    double number(TrafficYear one) => double.parse(one.value);
    final highest = years.reduce((a, b) => number(b) > number(a) ? b : a);
    final top = number(highest);
    // Another source counts in another way.
    final changes = [
      for (final (index, one) in years.indexed)
        if (index > 0 && one.source != years[index - 1].source) one.year,
    ];
    String text(TrafficYear one) =>
        '${one.year} : '
        '${formatFigure(one.value, indicator.unit, indicator.decimals)}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 4,
      children: [
        if (changes.isEmpty)
          Text('Année la plus forte, ${text(highest)}', style: small),
        SizedBox(
          height: _height,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              for (var year = first; year <= last; year++)
                Expanded(
                  child: switch (byYear[year]) {
                    null => const SizedBox.shrink(),
                    final one => Tooltip(
                      message: text(one),
                      // The whole height answers the pointer, even above a short bar.
                      child: Container(
                        height: _height,
                        alignment: Alignment.bottomCenter,
                        padding: const EdgeInsets.symmetric(horizontal: 1),
                        color: Colors.transparent,
                        child: Container(
                          height: top > 0
                              ? (number(one) / top * _height).clamp(
                                  1.0,
                                  _height,
                                )
                              : 1,
                          decoration: BoxDecoration(
                            color: year == day.year
                                ? palette.primary
                                : palette.primary.withValues(
                                    alpha:
                                        changes
                                            .where((change) => change <= year)
                                            .length
                                            .isEven
                                        ? 0.55
                                        : 0.3,
                                  ),
                            borderRadius: const BorderRadius.vertical(
                              top: Radius.circular(2),
                            ),
                          ),
                        ),
                      ),
                    ),
                  },
                ),
            ],
          ),
        ),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('$first', style: small),
            Text('$last', style: small),
          ],
        ),
        for (final year in changes)
          Text(
            'La façon de compter change en $year : ne comparez pas avec les années d’avant.',
            style: small,
          ),
      ],
    );
  }
}
