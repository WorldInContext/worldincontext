import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'format.dart';

/// What the total of an indicator is made of, such as the functions of the public spending: one
/// card for each [Dimension]. Nothing when no source gives it that day.
List<Widget> breakdownSection(Indicator indicator, List<Figure> figures) => [
  for (final dimension in indicator.dimensions)
    if (_partsOf(figures, dimension) case final parts when parts.isNotEmpty)
      _BreakdownCard(indicator, dimension, figures, parts),
];

/// The largest first. Of the most trusted source that has some: two sources are never mixed.
List<Figure> _partsOf(List<Figure> figures, Dimension dimension) {
  final parts = figures.where(
    (one) =>
        one.value != null &&
        one.dimensions.length == 1 &&
        one.dimensions.containsKey(dimension.code),
  );
  if (parts.isEmpty) return const [];
  bool same(Figure one) =>
      one.source.name == parts.first.source.name &&
      one.population == parts.first.population &&
      one.unit.label == parts.first.unit.label;
  return parts.where(same).toList()
    ..sort((a, b) => _number(b).compareTo(_number(a)));
}

double _number(Figure figure) => double.parse(figure.value!);

class _BreakdownCard extends StatelessWidget {
  const _BreakdownCard(
    this.indicator,
    this.dimension,
    this.figures,
    this.parts,
  );

  final Indicator indicator;
  final Dimension dimension;
  final List<Figure> figures;
  final List<Figure> parts;

  /// Whether the parts are clearly less than their total, more than by rounding.
  bool get _isPartial {
    final first = parts.first;
    final total = figures
        .where(
          (one) =>
              one.value != null &&
              one.dimensions.isEmpty &&
              one.source.name == first.source.name &&
              one.population == first.population,
        )
        .firstOrNull;
    if (total == null) return false;
    final sum = parts.fold(0.0, (sum, part) => sum + _number(part));
    return sum < _number(total) * 0.97;
  }

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    final muted = TextStyle(fontSize: 12, color: palette.mutedText);
    final first = parts.first;
    final widest = _number(first);
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 10,
        children: [
          Text(
            'Répartition, ${formatPeriod(first.period)}',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          for (final part in parts)
            ShareBar(
              name: dimension.nameOf('${part.dimensions[dimension.code]}'),
              value:
                  '${formatNumber(roundNumber(part.value!, indicator.decimals))}'
                  '\u00A0${part.unit.label}',
              share: widest > 0
                  ? (_number(part) / widest).clamp(0.0, 1.0)
                  : 0.0,
            ),
          Text(
            _isPartial
                ? 'La source ne détaille pas tout : la somme est inférieure au total.'
                : 'Chaque chiffre est arrondi : la somme peut différer un peu du total.',
            style: muted,
          ),
          Text('Source : ${first.source.publisher}', style: muted),
        ],
      ),
    );
  }
}

/// A name, its figure, and a bar as long as its share.
class ShareBar extends StatelessWidget {
  const ShareBar({
    super.key,
    required this.name,
    required this.value,
    required this.share,
  });

  final String name, value;

  /// Of the width, for the bar.
  final double share;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 4,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 8,
          children: [
            Expanded(child: Text(name)),
            Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
          ],
        ),
        Align(
          alignment: Alignment.centerLeft,
          child: FractionallySizedBox(
            widthFactor: share,
            child: Container(
              height: 8,
              decoration: BoxDecoration(
                color: ThemeTokens.of(context).palette.primary,
                borderRadius: const BorderRadius.horizontal(
                  right: Radius.circular(4),
                ),
              ),
            ),
          ),
        ),
      ],
    ),
  );
}
