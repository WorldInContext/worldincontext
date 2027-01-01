import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../config.dart';
import '../format.dart';
import '../parts.dart';
import 'works_controller.dart';
import '../languages.dart';

/// How each nature is written.
extension WorkTexts on WorkNature {
  String get title => switch (this) {
    WorkNature.works => texts.works,
    WorkNature.purchases => texts.purchases,
    WorkNature.grants => texts.grants,
  };

  /// What is counted, in several words.
  String get many => switch (this) {
    WorkNature.works => texts.worksMany,
    WorkNature.purchases => texts.purchasesMany,
    WorkNature.grants => texts.grantsMany,
  };

  String get none => switch (this) {
    WorkNature.works => texts.worksNone,
    WorkNature.purchases => texts.purchasesNone,
    WorkNature.grants => texts.grantsNone,
  };

  String count(int count) => counted(count, switch (this) {
    WorkNature.works => texts.worksCount,
    WorkNature.purchases => texts.purchasesCount,
    WorkNature.grants => texts.grantsCount,
  });

  String withoutPlace(int count) => counted(count, switch (this) {
    WorkNature.works => texts.worksWithoutPlace,
    WorkNature.purchases => texts.purchasesWithoutPlace,
    WorkNature.grants => texts.grantsWithoutPlace,
  });
}

/// The works of the place that is open, or the search and the list of places.
class WorksPanel extends StatelessWidget {
  const WorksPanel({super.key, required this.works, required this.onDay});

  final WorksController works;

  /// Changes the day of the whole screen.
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => switch (works.open) {
    // The key starts each place at the top.
    final place? => _PlacePanel(
      key: ValueKey(place.id),
      works: works,
      place: place,
    ),
    null => _PlacesPanel(works: works, onDay: onDay),
  };
}

class _PlacesPanel extends StatefulWidget {
  const _PlacesPanel({required this.works, required this.onDay});

  final WorksController works;
  final ValueChanged<DateTime> onDay;

  @override
  State<_PlacesPanel> createState() => _PlacesPanelState();
}

class _PlacesPanelState extends State<_PlacesPanel> {
  late String _search = widget.works.search;

  void _find(String search) {
    setState(() => _search = search);
    widget.works.searchFor(search.trim());
  }

  @override
  Widget build(BuildContext context) {
    final works = widget.works;
    return Panel(
      title: texts.titleOn(works.nature.title, formatDay(works.day)),
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          InputField(
            label: texts.searchTitles,
            hint: workSearches[works.nature]!.first.search.split(',').first,
            help: texts.searchTitlesHelp,
            value: _search,
            onChanged: (text) => setState(() => _search = text ?? ''),
            onSubmitted: _find,
            suffix: ActionButton(
              label: texts.searchButton,
              icon: Icons.search,
              iconOnly: true,
              variant: Variant.plain,
              onPressed: () => _find(_search),
            ),
          ),
          _Choices(
            choices: [
              (label: texts.everything, value: ''),
              for (final (:label, :search) in workSearches[works.nature]!)
                (label: label, value: search),
            ],
            chosen: works.search,
            onChosen: _find,
          ),
          if (works.places.error case final error?)
            Failure(error: error, onRetry: works.retry)
          else if (works.places.value case final found?)
            ..._found(found)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _found(WorkPlaces found) {
    final nature = widget.works.nature;
    if (found.sources.isEmpty) {
      return [Empty(texts.noneInData(nature.none))];
    }
    final places = [...found.places];
    if (places.length > SearchList.most) {
      places.sort((a, b) => b.works.compareTo(a.works));
    } else {
      places.sort(
        (a, b) => foldText(formatPlace(a)).compareTo(foldText(formatPlace(b))),
      );
    }
    return [
      if (found.count == 0)
        Empty(texts.noneOnDay(nature.none))
      else ...[
        Text(
          texts.worksInPlaces(
            nature.count(found.count),
            counted(found.places.length, texts.placesCount),
          ),
          style: bold,
        ),
        if (found.withoutPlace > 0)
          Text(nature.withoutPlace(found.withoutPlace)),
      ],
      // The days of each source are said only when they explain a hole.
      if (found.count == 0)
        for (final source in found.sources)
          if (_nearest(source) case final day?)
            Notice(
              icon: Icons.event_busy,
              message: _covered(source),
              action: ActionButton(
                label: texts.goToYear(day.year),
                size: ControlSize.small,
                variant: Variant.outlined,
                onPressed: () => widget.onDay(day),
              ),
            ),
      if (places.isNotEmpty)
        SearchList(
          controller: widget.works,
          items: places,
          textOf: formatPlace,
          row: (place) => ListRow(
            label: formatPlace(place),
            detail: [
              texts.codeIs(placeLevelLabel(place.level), place.code),
              if (place.point == null) texts.noMarkSentence,
            ].join('. '),
            leading: Icon(
              place.point == null
                  ? Icons.location_off_outlined
                  : Icons.place_outlined,
            ),
            trailing: Tag(formatNumber('${place.works}')),
            onTap: () => widget.works.openPlace(place),
          ),
          label: texts.findPlace,
          empty: texts.noPlaceNamed,
          cut: (count) => texts.placesCut(
            SearchList.most,
            formatNumber('$count'),
            nature.many,
          ),
        ),
      for (final source in found.sources) SourceCard(source),
    ];
  }

  /// The days that [source] covers. It has one of them, or nothing would explain the hole.
  String _covered(Source source) => switch ((source.firstDay, source.lastDay)) {
    (final first?, final last?) => texts.dataFromTo(
      source.publisher,
      formatDay(first),
      formatDay(last),
    ),
    (final first?, null) => texts.dataFrom(source.publisher, formatDay(first)),
    (_, final last) => texts.dataTo(source.publisher, formatDay(last!)),
  };

  /// The day of [source] closest to the one shown. Null if it covers it.
  DateTime? _nearest(Source source) {
    final Source(:firstDay, :lastDay) = source;
    final day = widget.works.day;
    if (firstDay != null && day.isBefore(firstDay)) return firstDay;
    if (lastDay != null && day.isAfter(lastDay)) return lastDay;
    return null;
  }
}

class _PlacePanel extends StatefulWidget {
  const _PlacePanel({super.key, required this.works, required this.place});

  final WorksController works;
  final WorkPlace place;

  @override
  State<_PlacePanel> createState() => _PlacePanelState();
}

class _PlacePanelState extends State<_PlacePanel> {
  /// A department can have 3,000 works: they are shown little by little.
  static const _step = 100;

  int _shown = _step;

  @override
  Widget build(BuildContext context) {
    final _PlacePanel(:works, :place) = widget;
    final found = works.works;
    return Panel(
      title: formatPlace(place),
      scrollable: true,
      actions: [
        IconAction(Icons.close, texts.backToList, onPressed: works.close),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(
            texts.placeOnDay(
              texts.codeIs(placeLevelLabel(place.level), place.code),
              formatDay(works.day),
            ),
          ),
          if (works.search.isNotEmpty) Text(texts.onlyTitlesWith(works.search)),
          if (found.error case final error?)
            Failure(error: error, onRetry: works.retry)
          else if (found.value case final found?)
            ..._cards(found)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _cards(PlaceWorks found) {
    final _PlacePanel(:works, :place) = widget;
    final nature = works.nature;
    if (found.works.isEmpty) {
      return [Empty(texts.noneOnDay(nature.none))];
    }
    final codes = {for (final work in found.works) work.source};
    return [
      if (place.level != 'address')
        Notice(icon: Icons.info_outline, message: texts.placeIsRough),
      if (works.nature != WorkNature.grants && found.works.length > 1)
        Notice(
          icon: Icons.info_outline,
          message: works.nature == WorkNature.works
              ? texts.worksOverlap
              : texts.purchasesOverlap,
        ),
      for (final work in found.works.take(_shown))
        _WorkCard(work, found.amountKinds, works.nature),
      if (found.works.length > _shown) ...[
        Text(
          texts.worksCut(_shown, nature.many, formatNumber('${found.total}')),
        ),
        ActionButton(
          label: texts.showMore,
          variant: Variant.outlined,
          onPressed: () => setState(() => _shown += _step),
        ),
      ],
      if (found.works.length <= _shown && found.total > found.works.length)
        Text(
          texts.worksHighest(
            formatNumber('${found.works.length}'),
            formatNumber('${found.total}'),
            nature.many,
          ),
        ),
      for (final source in works.places.value?.sources ?? const <Source>[])
        if (codes.contains(source.code)) SourceCard(source),
    ];
  }
}

class _Choices<T> extends StatelessWidget {
  const _Choices({
    required this.choices,
    required this.chosen,
    required this.onChosen,
  });

  final List<({String label, T value})> choices;
  final T chosen;
  final ValueChanged<T> onChosen;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 8,
    children: [
      for (final (:label, :value) in choices)
        Semantics(
          selected: value == chosen,
          child: ActionButton(
            label: label,
            size: ControlSize.small,
            variant: value == chosen ? Variant.filled : Variant.outlined,
            tone: value == chosen ? Tone.primary : Tone.neutral,
            onPressed: () => onChosen(value),
          ),
        ),
    ],
  );
}

class _WorkCard extends StatelessWidget {
  const _WorkCard(this.work, this.kinds, this.nature);

  final Work work;
  final List<AmountKind> kinds;
  final WorkNature nature;

  @override
  Widget build(BuildContext context) {
    final amounts = {for (final amount in work.amounts) amount.kind: amount};
    final isGrant = nature == WorkNature.grants;
    final hasCost = kinds.any(
      (kind) => kind.isCost && amounts.containsKey(kind.code),
    );
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(work.title, style: bold),
          if (!hasCost && !isGrant) Tag(texts.costUnknown, tone: Tone.warning),
          for (final kind in kinds)
            if (amounts[kind.code] case final amount?)
              Tooltip(
                message: kind.description,
                child: Wrap(
                  spacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(texts.labelled(kind.name, '').trimRight()),
                    Text(
                      formatAmount(amount),
                      style: kind.isCost || isGrant
                          ? const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                            )
                          : null,
                    ),
                  ],
                ),
              ),
          if (work.owner.isNotEmpty)
            Muted(isGrant ? texts.payer(work.owner) : texts.ledBy(work.owner)),
          if (work.contractors.isNotEmpty)
            Muted(
              (isGrant ? texts.associations : texts.contractors)(
                work.contractors.length,
                work.contractors.map(contractorLabel).join(', '),
              ),
            ),
          if (work.program.isNotEmpty) Muted(texts.programme(work.program)),
          Muted(texts.periodIs(formatPeriod(work.period))),
          if (!work.period.certain)
            Tag(texts.periodUncertain, tone: Tone.warning),
        ],
      ),
    );
  }
}
