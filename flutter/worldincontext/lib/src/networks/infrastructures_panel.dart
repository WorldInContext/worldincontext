import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../format.dart';
import '../icons.dart';
import 'infrastructures_api.dart';
import 'infrastructures_controller.dart';
import '../parts.dart';
import 'traffic_section.dart';

/// The infrastructure that is open, or what was built on the day.
class InfrastructuresPanel extends StatelessWidget {
  const InfrastructuresPanel({
    super.key,
    required this.infrastructures,
    required this.onDay,
  });

  final InfrastructuresController infrastructures;
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => switch (infrastructures.open) {
    final point? => _PointPanel(
      key: ValueKey(point.id),
      infrastructures: infrastructures,
      point: point,
    ),
    null => _ListPanel(infrastructures: infrastructures, onDay: onDay),
  };
}

class _ListPanel extends StatefulWidget {
  const _ListPanel({required this.infrastructures, required this.onDay});

  final InfrastructuresController infrastructures;
  final ValueChanged<DateTime> onDay;

  @override
  State<_ListPanel> createState() => _ListPanelState();
}

class _ListPanelState extends State<_ListPanel> {
  /// Beyond this, the user looks for one by its name.
  static const _rows = 100;

  String _search = '';

  InfrastructuresController get infrastructures => widget.infrastructures;

  @override
  Widget build(BuildContext context) {
    final InfrastructuresController(:kinds, :kind, :found, :territory) =
        infrastructures;
    return Panel(
      title: 'Infrastructures au ${formatDay(infrastructures.day)}',
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (kinds.error ?? found.error case final error?)
            Failure(error: error, onRetry: infrastructures.retry)
          else if (kinds.value?.isEmpty ?? false)
            const Empty('Aucune infrastructure n’est publiée.')
          else if (kind == null)
            const Waiting()
          else ...[
            ChoiceField<String>(
              label: 'Montrer',
              buttons: true,
              value: kind.code,
              options: [
                for (final kind in kinds.value!)
                  Option(
                    kind.code,
                    kind.name,
                    icon: AppIcons.ofInfrastructure(kind.code),
                  ),
              ],
              onChanged: (code) => infrastructures.choose(
                kinds.value!.firstWhere((kind) => kind.code == code),
              ),
            ),
            if (kind.categories.length > 1)
              SelectField<String>(
                label: 'Seulement',
                value: infrastructures.category,
                hint: 'Tout',
                options: [
                  for (final MapEntry(key: code, value: name)
                      in kind.categories.entries)
                    Option(code, name),
                ],
                onChanged: infrastructures.chooseCategory,
              ),
            if (kind.description.isNotEmpty) Text(kind.description),
            if (territory != null)
              Align(
                alignment: Alignment.centerLeft,
                child: ActionButton(
                  label: '${formatNames(territory.names)} : revenir au monde',
                  icon: Icons.public,
                  size: ControlSize.small,
                  variant: Variant.outlined,
                  tone: Tone.neutral,
                  onPressed: () => infrastructures.lookIn(null),
                ),
              )
            else
              Text(
                kind.isLine
                    ? 'Le monde entier ne montre que les principaux tracés. Choisissez un territoire '
                          'sur la carte pour voir tous ceux qui le touchent.'
                    : 'Choisissez un territoire sur la carte pour ne voir que les siens.',
              ),
            if (found.value case final value?)
              ..._found(kind, value)
            else
              const Waiting(),
          ],
        ],
      ),
    );
  }

  List<Widget> _found(InfrastructureKind kind, Infrastructures found) {
    final day = infrastructures.day;
    final search = foldText(_search.trim());
    final all = infrastructures.points;
    final points = [
      for (final point in all)
        if (foldText('${point.name} ${point.place} ${point.code}')
            .contains(search))
          point,
    ];
    return [
      if (all.isNotEmpty)
        Text(
          '${kind.name} : ${formatNumber('${infrastructures.category == null ? found.total : all.length}')}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        )
      else if (infrastructures.lines.isEmpty) ...[
        const Empty('Rien de connu ici à cette date.'),
        // A source says rarely since when things are there.
        for (final source in found.sources)
          if (source.firstDay case final first? when day.isBefore(first))
            Notice(
              icon: Icons.event_busy,
              message:
                  '${source.publisher} : rien avant le ${formatDay(first)}.',
              action: ActionButton(
                label: 'Aller au ${formatDay(first)}',
                size: ControlSize.small,
                variant: Variant.outlined,
                onPressed: () => widget.onDay(first),
              ),
            ),
      ],
      if (found.total > found.points.length)
        Text(
          'Seuls les ${formatNumber('${found.points.length}')} éléments les plus importants '
          'sont affichés, sur ${formatNumber('${found.total}')}. Choisissez un territoire '
          'pour voir les autres.',
        ),
      if (infrastructures.lines.any((line) => !line.certain))
        const Notice(
          icon: Icons.info_outline,
          message:
              'En pointillés : la source ne dit pas si ces lignes existaient encore à cette '
              'date.',
        ),
      if (all.length > _rows)
        InputField(
          label: 'Trouver un nom ou une ville',
          value: _search,
          onChanged: (text) => setState(() => _search = text ?? ''),
        ),
      if (points.isNotEmpty)
        Column(
          children: [
            for (final point in points.take(_rows))
              ListRow(
                label: formatInfrastructure(point),
                detail: [
                  ?kind.categories[point.category],
                  if (point.place.isNotEmpty) point.place,
                ].join(' · '),
                leading: Icon(AppIcons.ofInfrastructure(kind.code)),
                trailing: point.size == null
                    ? null
                    : Tag(formatSize(point.size!, kind.unit)),
                onTap: () => infrastructures.openPoint(point),
              ),
          ],
        )
      else if (all.isNotEmpty)
        const Empty('Rien de ce nom ou dans cette ville.'),
      if (points.length > _rows)
        Text(
          'Affichage de $_rows sur ${formatNumber('${points.length}')}, les plus importants '
          'd’abord.',
        ),
      for (final source in found.sources) ..._source(source),
    ];
  }
}

List<Widget> _source(InfrastructureSource source) => [
  SourceCard(source),
  if (source.note.isNotEmpty) Text(source.note),
];

class _PointPanel extends StatelessWidget {
  const _PointPanel({
    super.key,
    required this.infrastructures,
    required this.point,
  });

  final InfrastructuresController infrastructures;
  final InfrastructurePoint point;

  @override
  Widget build(BuildContext context) {
    final kind = infrastructures.kind!;
    final InfrastructurePoint(:period, :seenOn) = point;
    return Panel(
      title: formatInfrastructure(point),
      scrollable: true,
      actions: [
        ActionButton(
          label: 'Revenir à la liste',
          icon: Icons.close,
          iconOnly: true,
          variant: Variant.plain,
          tone: Tone.neutral,
          onPressed: infrastructures.close,
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          for (final (label, value) in [
            ('Nature', kind.categories[point.category] ?? point.category),
            if (point.size case final size?)
              ('Taille', formatSize(size, kind.unit)),
            ('Lieu', point.place),
            ('Code', point.code),
            ('Propriétaire', point.owner),
            ('Dates', formatSpan(period.from, period.to)),
          ])
            if (value.isNotEmpty) SelectableText('$label : $value'),
          if (seenOn != null)
            Text('La source le connaissait au ${formatDay(seenOn)}.'),
          if (!period.certain)
            const Tag('Existence incertaine à cette date', tone: Tone.warning),
          if (infrastructures.traffic.error case final error?)
            Failure(error: error, onRetry: infrastructures.retry)
          else if (infrastructures.traffic.loading)
            const Waiting()
          else
            for (final traffic
                in infrastructures.traffic.value ?? const <Traffic>[])
              TrafficSection(traffic, day: infrastructures.day),
          if (point.evidence.isNotEmpty)
            SourceLink(point.evidence, label: 'En savoir plus'),
          for (final source
              in infrastructures.found.value?.sources ??
                  const <InfrastructureSource>[])
            if (source.code == point.source) ..._source(source),
        ],
      ),
    );
  }
}
