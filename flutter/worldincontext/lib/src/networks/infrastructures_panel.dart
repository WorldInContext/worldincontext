import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart' show Source;
import '../format.dart';
import '../icons.dart';
import 'infrastructures_api.dart';
import 'infrastructures_controller.dart';
import '../parts.dart';
import 'traffic_section.dart';
import '../languages.dart';
import '../links_api.dart';
import '../ties.dart';

/// The infrastructure that is open, or what was built on the day.
class InfrastructuresPanel extends StatelessWidget {
  const InfrastructuresPanel({
    super.key,
    required this.infrastructures,
    required this.ties,
    required this.onDay,
  });

  final InfrastructuresController infrastructures;
  final Ties ties;
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => switch (infrastructures.open) {
    final point? => _PointPanel(
      key: ValueKey(point.id),
      infrastructures: infrastructures,
      ties: ties,
      point: point,
    ),
    null => _ListPanel(infrastructures: infrastructures, onDay: onDay),
  };
}

class _ListPanel extends StatelessWidget {
  const _ListPanel({required this.infrastructures, required this.onDay});

  final InfrastructuresController infrastructures;
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) {
    final InfrastructuresController(:kinds, :kind, :found, :territory) =
        infrastructures;
    return Panel(
      title: texts.titleOn(
        kind?.name ?? texts.infrastructures,
        formatDay(infrastructures.day),
      ),
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (kinds.error ?? found.error case final error?)
            Failure(error: error, onRetry: infrastructures.retry)
          else if (kinds.value != null && kind == null)
            Empty(texts.infrastructuresUnpublished)
          else if (kind == null)
            const Waiting()
          else ...[
            if (kind.categories.length > 1)
              SelectField<String>(
                label: texts.only,
                value: infrastructures.category,
                hint: texts.everything,
                options: [
                  for (final MapEntry(key: code, value: name)
                      in kind.categories.entries)
                    Option(code, name),
                ],
                onChanged: infrastructures.chooseCategory,
              ),
            if (kind.description.isNotEmpty) Text(kind.description),
            if (territory != null)
              BackToWorld(
                formatNames(territory.names),
                onPressed: () => infrastructures.lookIn(null),
              )
            else
              Text(
                kind.isLine
                    ? texts.infrastructuresLines
                    : texts.infrastructuresChoose,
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
    final all = infrastructures.points;
    return [
      if (all.isNotEmpty)
        Text(
          texts.labelled(
            kind.name,
            formatNumber(
              '${infrastructures.category == null ? found.total : all.length}',
            ),
          ),
          style: bold,
        )
      else if (infrastructures.lines.isEmpty) ...[
        Empty(texts.infrastructuresNone),
        // A source says rarely since when things are there.
        for (final source in found.sources)
          if (source.firstDay case final first? when day.isBefore(first))
            Notice(
              icon: Icons.event_busy,
              message: texts.nothingBefore(source.publisher, formatDay(first)),
              action: ActionButton(
                label: texts.goToDay(formatDay(first)),
                size: ControlSize.small,
                variant: Variant.outlined,
                onPressed: () => onDay(first),
              ),
            ),
      ],
      if (found.total > found.points.length)
        Text(
          texts.infrastructuresMost(
            formatNumber('${found.points.length}'),
            formatNumber('${found.total}'),
          ),
        ),
      if (infrastructures.lines.any((line) => !line.certain))
        Notice(icon: Icons.info_outline, message: texts.dashedLines),
      if (all.isNotEmpty)
        SearchList(
          controller: infrastructures,
          items: all,
          textOf: (point) => '${point.name} ${point.place} ${point.code}',
          row: (point) => ListRow(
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
          label: texts.findNameOrCity,
          empty: texts.infrastructuresNobody,
          cut: (count) =>
              texts.infrastructuresCut(SearchList.most, formatNumber('$count')),
        ),
      for (final source in found.sources) SourceCard(source),
    ];
  }
}

class _PointPanel extends StatelessWidget {
  const _PointPanel({
    super.key,
    required this.infrastructures,
    required this.ties,
    required this.point,
  });

  final InfrastructuresController infrastructures;
  final Ties ties;
  final InfrastructurePoint point;

  @override
  Widget build(BuildContext context) {
    final kind = infrastructures.kind!;
    final InfrastructurePoint(:period, :seenOn) = point;
    return Panel(
      title: formatInfrastructure(point),
      scrollable: true,
      actions: [
        IconAction(
          Icons.close,
          texts.backToList,
          onPressed: infrastructures.close,
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          for (final (label, value) in [
            (
              texts.institutionKind,
              kind.categories[point.category] ?? point.category,
            ),
            if (point.size case final size?)
              (texts.size, formatSize(size, kind.unit)),
            (texts.place, point.place),
            (texts.code, point.code),
            (texts.owner, point.owner),
            (texts.dates, formatSpan(period.from, period.to)),
          ])
            if (value.isNotEmpty) SelectableText(texts.labelled(label, value)),
          if (seenOn != null) Text(texts.seenOn(formatDay(seenOn))),
          if (!period.certain)
            Tag(texts.existenceUncertain, tone: Tone.warning),
          if (infrastructures.traffic.error case final error?)
            Failure(error: error, onRetry: infrastructures.retry)
          else if (infrastructures.traffic.loading)
            const Waiting()
          else
            for (final traffic
                in infrastructures.traffic.value ?? const <Traffic>[])
              TrafficSection(traffic, day: infrastructures.day),
          if (point.linksKey.isNotEmpty)
            TiesSection(ties: ties, party: Party.monument(point.linksKey)),
          ItemLinks(
            point.linksKey,
            page: point.evidence,
            pageLabel: texts.learnMore,
          ),
          for (final source
              in infrastructures.found.value?.sources ?? const <Source>[])
            if (source.code == point.source) SourceCard(source),
        ],
      ),
    );
  }
}
