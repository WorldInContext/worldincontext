import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'format.dart';
import 'icons.dart';
import 'parts.dart';
import 'progress_api.dart';
import 'progress_controller.dart';
import 'languages.dart';

/// The width under which the countries are in a window.
const _wide = 840.0;

/// How many sources are listed as just read.
const _mostRead = 6;

const _title = TextStyle(fontSize: 20, fontWeight: FontWeight.w700);
const _figures = TextStyle(fontFeatures: [FontFeature.tabularFigures()]);

/// `2024`, or `15 March 2026` for a day inside a year.
String formatLastDay(DateTime day) =>
    day.month == 12 && day.day == 31 ? '${day.year}' : formatDay(day);

/// `Since 1960 · latest data: 2024`.
String formatReach(DateTime? first, DateTime? last) => switch ((first, last)) {
  (null, null) => texts.reachNone,
  (final first?, null) => texts.reachFrom(first.year),
  (null, final last?) => texts.reachUntil(formatLastDay(last)),
  (final first?, final last?) => texts.reachBetween(
    first.year,
    formatLastDay(last),
  ),
};

/// `country, 96 regions or departments, 34,900 municipalities or cities`.
String formatLevels(KnownTopic topic) => [
  for (final (:level, :items) in topic.levels)
    switch (level) {
      'country' when items == null => texts.levelsCountry,
      'country' => counted(items!, texts.levelsItems),
      'division' => counted(items ?? 0, texts.levelsDivisions),
      'city' => counted(items ?? 0, texts.levelsCities),
      _ => level,
    },
].join(', ');

/// How often a source is read again, and when it was for the last time.
///
/// If the source could not be reached, only the day of the copy matters.
String formatReading(ProgressSource source) => [
  switch ((source.copiedOn, source.readAt)) {
    (final day?, _) => texts.readingCopy(formatDay(day)),
    (_, final day?) => texts.readingOn(formatDay(day)),
    _ => texts.readingUnknown,
  },
  switch (source.refreshDays) {
    _ when source.copiedOn != null => texts.readingRetried,
    null => texts.readingFixed,
    1 => texts.readingDaily,
    final days => texts.readingEvery(days),
  },
].join(', ');

/// What is known of the world or of one country, by sector and topic, and what is left to do.
class ProgressView extends StatelessWidget {
  const ProgressView({super.key, required this.progress});

  final ProgressController progress;

  @override
  Widget build(BuildContext context) {
    final value = progress.progress.value;
    if (progress.progress.error case final error?) {
      return Failure(error: error, onRetry: progress.retry);
    }
    if (value == null) return const Waiting();
    if (value.topics.isEmpty || value.countries.isEmpty) {
      return Empty(texts.progressNone);
    }
    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= _wide;
        final main = SingleChildScrollView(
          // A new country starts at the top.
          key: ValueKey(progress.country?.id),
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 900),
              child: _Report(progress: progress, value: value, wide: wide),
            ),
          ),
        );
        if (!wide) return main;
        return SplitLayout(
          breakpoint: _wide,
          main: main,
          side: Padding(
            padding: const EdgeInsets.all(12),
            child: Panel(
              title: texts.countries,
              scrollable: true,
              fill: true,
              child: _Countries(progress: progress, value: value),
            ),
          ),
        );
      },
    );
  }
}

class _Report extends StatefulWidget {
  const _Report({
    required this.progress,
    required this.value,
    required this.wide,
  });

  final ProgressController progress;
  final Progress value;
  final bool wide;

  @override
  State<_Report> createState() => _ReportState();
}

class _ReportState extends State<_Report> {
  final _open = <String>{};

  /// Only what is missing or old.
  bool _toDo = false;

  @override
  Widget build(BuildContext context) {
    final _Report(:progress, :value, :wide) = widget;
    final country = progress.country;
    final known = progress.known;
    final share = country == null
        ? value.share
        : Share(
            recent: country.recent,
            known: country.known,
            total: value.expected,
          );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 16,
      children: [
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 8,
          children: [
            Semantics(
              header: true,
              child: Text(
                country == null
                    ? texts.progressTitle
                    : formatNames(country.names),
                style: _title,
              ),
            ),
            Text(
              country == null
                  ? texts.progressWorld(
                      texts.percent('${share.percent}'),
                      counted(value.expected, texts.subjects),
                      counted(
                        value.countries.length,
                        texts.countriesOrTerritories,
                      ),
                    )
                  : texts.progressCountry(
                      counted(share.known, texts.subjects),
                      share.total,
                      share.recent,
                    ),
            ),
            _Bar(share, height: 14),
            const _Legend(),
          ],
        ),
        ButtonStrip(
          children: [
            if (country != null)
              ActionButton(
                label: texts.allCountries,
                icon: Icons.arrow_back,
                variant: Variant.outlined,
                tone: Tone.neutral,
                onPressed: () => progress.choose(null),
              ),
            if (!wide)
              ActionButton(
                label: country == null
                    ? texts.chooseCountry
                    : texts.otherCountry,
                icon: Icons.search,
                variant: Variant.tonal,
                onPressed: () => showModal<void>(
                  context,
                  title: texts.chooseCountry,
                  maxWidth: 460,
                  builder: (context) => _Countries(
                    progress: progress,
                    value: value,
                    onChosen: () => Navigator.pop(context),
                  ),
                ),
              ),
            ShownButton(
              label: texts.toComplete,
              icon: Icons.checklist,
              shown: _toDo,
              onPressed: () => setState(() => _toDo = !_toDo),
            ),
          ],
        ),
        if (country != null && known.error != null)
          Failure(error: known.error!, onRetry: progress.retry)
        else if (country != null && known.value == null)
          const Waiting()
        else
          ..._sectors(country == null ? null : known.value),
        if (country == null) _Readings(value: value),
        Text(texts.progressNote, style: mutedStyle(context, 13)),
      ],
    );
  }

  Iterable<Widget> _sectors(Map<String, KnownTopic>? known) sync* {
    final value = widget.value;
    var any = false;
    for (final MapEntry(key: sector, value: topics) in value.sectors.entries) {
      final shares = {
        for (final topic in topics)
          topic: known == null
              ? value.shareOf(topic)
              : Share(
                  recent: known[topic.code]?.isRecent ?? false ? 1 : 0,
                  known: known.containsKey(topic.code) ? 1 : 0,
                  total: 1,
                ),
      };
      final shown = [
        for (final topic in topics)
          if (!_toDo ||
              shares[topic]!.old > 0 ||
              topic.isExpected && shares[topic]!.missing > 0)
            topic,
      ];
      if (shown.isEmpty) continue;
      any = true;
      yield _Sector(
        name: sector,
        share: Share.sum([
          for (final topic in topics)
            if (topic.isExpected) shares[topic]!,
        ]),
        found: topics.where((topic) => shares[topic]!.known > 0).length,
        topics: topics.length,
        isOpen: _toDo || _open.contains(sector),
        // Everything is open while looking for what is left to do.
        onToggle: _toDo
            ? null
            : () => setState(() {
                if (!_open.remove(sector)) _open.add(sector);
              }),
        children: [
          for (final topic in shown)
            known == null
                ? _WorldLine(value: value, topic: topic, share: shares[topic]!)
                : _CountryLine(
                    value: value,
                    topic: topic,
                    known: known[topic.code],
                  ),
        ],
      );
    }
    if (!any) yield Empty(texts.progressComplete);
  }
}

class _Sector extends StatelessWidget {
  const _Sector({
    required this.name,
    required this.share,
    required this.found,
    required this.topics,
    required this.isOpen,
    required this.onToggle,
    required this.children,
  });

  final String name;

  /// Of the topics that are expected everywhere. Its total is 0 if there is none.
  final Share share;

  /// The topics with some data, among all the [topics] of the sector.
  final int found, topics;

  final bool isOpen;

  /// Null when it cannot be closed.
  final VoidCallback? onToggle;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Panel(
    padding: EdgeInsets.zero,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // One button, that says its name and its share.
        MergeSemantics(
          child: Semantics(
            button: onToggle != null,
            expanded: isOpen,
            child: InkWell(
              onTap: onToggle,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 8,
                  children: [
                    Row(
                      spacing: 8,
                      children: [
                        Expanded(
                          child: IconTitle(name, icon: AppIcons.ofSector(name)),
                        ),
                        Text(
                          share.total == 0
                              ? texts.someOf(
                                  counted(found, texts.subjects),
                                  topics,
                                )
                              : texts.percent('${share.percent}'),
                          style: bold.merge(_figures),
                        ),
                        if (onToggle != null)
                          Icon(
                            isOpen ? Icons.expand_less : Icons.expand_more,
                            size: 20,
                          ),
                      ],
                    ),
                    if (share.total > 0) _Bar(share),
                  ],
                ),
              ),
            ),
          ),
        ),
        if (isOpen)
          for (final child in children) ...[const Divider(height: 1), child],
      ],
    ),
  );
}

/// A topic for the whole world: how many countries have it.
class _WorldLine extends StatelessWidget {
  const _WorldLine({
    required this.value,
    required this.topic,
    required this.share,
  });

  final Progress value;
  final ProgressTopic topic;
  final Share share;

  @override
  Widget build(BuildContext context) => InkWell(
    onTap: topic.sources.isEmpty
        ? null
        : () => showModal<void>(
            context,
            title: topic.name,
            maxWidth: 520,
            builder: (_) => _Sources(value: value, codes: topic.sources),
          ),
    child: Padding(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 6,
        children: [
          Row(
            spacing: 8,
            children: [
              Expanded(child: Text(topic.name)),
              Text(
                topic.isExpected
                    ? texts.someOf(
                        counted(share.known, texts.countriesCount),
                        share.total,
                      )
                    : counted(share.known, texts.countriesCount),
                style: _figures,
              ),
            ],
          ),
          if (topic.isExpected) _Bar(share, height: 6),
          Text(
            topic.countries == 0
                ? texts.toDoNoData
                : sentence(
                    [
                      if (topic.lastDay case final day?)
                        texts.reachUntil(formatLastDay(day)),
                      ?_lastReading(value, topic.sources),
                      counted(topic.sources.length, texts.sourcesCount),
                    ].join(' · '),
                  ),
            style: mutedStyle(context, 13),
          ),
        ],
      ),
    ),
  );
}

String? _lastReading(Progress value, List<String> codes) {
  DateTime? last;
  for (final code in codes) {
    final readAt = value.sources[code]?.readAt;
    if (readAt != null && (last == null || readAt.isAfter(last))) last = readAt;
  }
  return last == null ? null : texts.updatedOn(formatDay(last));
}

/// A topic for one country: whether it is there, since when and until when.
class _CountryLine extends StatelessWidget {
  const _CountryLine({
    required this.value,
    required this.topic,
    required this.known,
  });

  final Progress value;
  final ProgressTopic topic;
  final KnownTopic? known;

  @override
  Widget build(BuildContext context) {
    final known = this.known;
    final (label, icon, tone) = switch (known) {
      null when topic.isExpected => (
        texts.toDo,
        Icons.radio_button_unchecked,
        Tone.neutral,
      ),
      null => (texts.nothingKnown, Icons.remove, Tone.neutral),
      KnownTopic(isRecent: true) => (texts.upToDate, Icons.check, Tone.success),
      _ => (texts.old, Icons.history, Tone.warning),
    };
    return InkWell(
      onTap: known == null
          ? null
          : () => showModal<void>(
              context,
              title: topic.name,
              maxWidth: 520,
              builder: (_) => _Sources(value: value, codes: known.sources),
            ),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(
          spacing: 12,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 4,
                children: [
                  Text(topic.name),
                  if (known != null) ...[
                    Text(
                      '${formatReach(known.firstDay, known.lastDay)} · '
                      '${formatLevels(known)}',
                      style: mutedStyle(context, 13),
                    ),
                    if (_lastReading(value, known.sources) case final reading?)
                      Muted(sentence(reading), size: 13),
                  ],
                ],
              ),
            ),
            Tag(label, icon: icon, tone: tone),
          ],
        ),
      ),
    );
  }
}

/// Where a topic comes from, and when each source was read.
class _Sources extends StatelessWidget {
  const _Sources({required this.value, required this.codes});

  final Progress value;
  final List<String> codes;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 16,
    children: [
      for (final code in codes)
        if (value.sources[code] case final source?)
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 6,
            children: [
              Text(
                source.publisher.isEmpty ? source.name : source.publisher,
                style: bold,
              ),
              if (source.publisher.isNotEmpty) Text(source.name),
              _Reading(source),
              Text(
                licenseLabel(source.license),
                style: mutedStyle(context, 13),
              ),
              SourceLink(source.url),
            ],
          ),
    ],
  );
}

class _Reading extends StatelessWidget {
  const _Reading(this.source);

  final ProgressSource source;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 4,
    crossAxisAlignment: WrapCrossAlignment.center,
    children: [
      Muted(formatReading(source), size: 13),
      if (source.isLate)
        Tag(texts.late, icon: Icons.schedule, tone: Tone.warning),
    ],
  );
}

/// The sources that are late, then the last ones that were read.
class _Readings extends StatelessWidget {
  const _Readings({required this.value});

  final Progress value;

  @override
  Widget build(BuildContext context) {
    final read = [
      for (final source in value.sources.values)
        if (source.readAt != null) source,
    ]..sort((a, b) => b.readAt!.compareTo(a.readAt!));
    if (read.isEmpty) return const SizedBox.shrink();
    final late = read.where((source) => source.isLate).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        for (final (title, sources) in [
          (texts.lateSources, late),
          (
            texts.lastUpdates,
            read.where((source) => !source.isLate).take(_mostRead).toList(),
          ),
        ])
          if (sources.isNotEmpty) ...[
            Semantics(header: true, child: Text(title, style: bold)),
            for (final source in sources)
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [Text(source.name), _Reading(source)],
              ),
            const SizedBox(height: 8),
          ],
      ],
    );
  }
}

/// Every country with its progress, by name or from the least known.
class _Countries extends StatefulWidget {
  const _Countries({
    required this.progress,
    required this.value,
    this.onChosen,
  });

  final ProgressController progress;
  final Progress value;
  final VoidCallback? onChosen;

  @override
  State<_Countries> createState() => _CountriesState();
}

class _CountriesState extends State<_Countries> {
  String _search = '';
  bool _leastFirst = false;

  @override
  Widget build(BuildContext context) {
    final _Countries(:progress, :value, :onChosen) = widget;
    final search = foldText(_search.trim());
    String name(ProgressCountry country) =>
        foldText(formatNames(country.names));
    final found = [
      for (final country in value.countries)
        if (name(country).contains(search)) country,
    ];
    found.sort((a, b) {
      final order = _leastFirst
          ? a.known.compareTo(b.known)
          : b.known.compareTo(a.known);
      return order != 0 ? order : name(a).compareTo(name(b));
    });
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 4,
      children: [
        InputField(
          label: texts.searchCountry,
          value: _search,
          onChanged: (text) => setState(() => _search = text ?? ''),
        ),
        Align(
          alignment: Alignment.centerLeft,
          child: ActionButton(
            label: _leastFirst ? texts.sortLeast : texts.sortMost,
            icon: Icons.swap_vert,
            variant: Variant.plain,
            tone: Tone.neutral,
            size: ControlSize.small,
            onPressed: () => setState(() => _leastFirst = !_leastFirst),
          ),
        ),
        if (found.isEmpty) Text(texts.noCountryNamed),
        for (final country in found)
          ListRow(
            label: formatNames(country.names),
            detail: nameLanguageNote(country.names),
            selected: country.id == progress.country?.id,
            trailing: Text(
              texts.percent(
                '${Share(recent: country.recent, known: country.known, total: value.expected).percent}',
              ),
              style: _figures,
            ),
            onTap: () {
              progress.choose(country.id);
              onChosen?.call();
            },
          ),
      ],
    );
  }
}

/// What is recent, what is old, and what is missing. The numbers are written beside.
class _Bar extends StatelessWidget {
  const _Bar(this.share, {this.height = 8});

  final Share share;
  final double height;

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    return ExcludeSemantics(
      child: ClipRRect(
        borderRadius: BorderRadius.circular(height / 2),
        child: SizedBox(
          height: height,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final (count, colour) in [
                (share.recent, palette.success),
                (share.old, palette.warning),
                (share.missing, palette.border),
              ])
                if (count > 0)
                  Expanded(
                    flex: count,
                    child: ColoredBox(color: colour),
                  ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Legend extends StatelessWidget {
  const _Legend();

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    return Wrap(
      spacing: 16,
      runSpacing: 4,
      children: [
        for (final (colour, name) in [
          (palette.success, texts.upToDate),
          (palette.warning, texts.old),
          (palette.border, texts.toDo),
        ])
          Row(
            mainAxisSize: MainAxisSize.min,
            spacing: 6,
            children: [
              Container(width: 12, height: 12, color: colour),
              Muted(name, size: 13),
            ],
          ),
      ],
    );
  }
}
