import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'format.dart';
import 'icons.dart';
import 'parts.dart';
import 'progress_api.dart';
import 'progress_controller.dart';

/// The width under which the countries are in a window.
const _wide = 840.0;

/// How many sources are listed as just read.
const _mostRead = 6;

const _title = TextStyle(fontSize: 20, fontWeight: FontWeight.w700);
const _bold = TextStyle(fontWeight: FontWeight.w700);
const _figures = TextStyle(fontFeatures: [FontFeature.tabularFigures()]);

TextStyle _small(BuildContext context) =>
    TextStyle(fontSize: 13, color: ThemeTokens.of(context).palette.mutedText);

/// `2024`, or `15 mars 2026` for a day inside a year.
String formatLastDay(DateTime day) =>
    day.month == 12 && day.day == 31 ? '${day.year}' : formatDay(day);

/// `Depuis 1960 · dernière donnée : 2024`.
String formatReach(DateTime? first, DateTime? last) => switch ((first, last)) {
  (null, null) => 'Sans date',
  (final first?, null) => 'Depuis ${first.year}, sans fin connue',
  (null, final last?) => 'Dernière donnée : ${formatLastDay(last)}',
  (final first?, final last?) =>
    'Depuis ${first.year} · dernière donnée : ${formatLastDay(last)}',
};

/// `pays, 96 régions ou départements, 34 900 communes ou villes`.
String formatLevels(KnownTopic topic) => [
  for (final (:level, :items) in topic.levels)
    switch (level) {
      'country' when items == null => 'pays',
      'country' => formatCount(items!, 'élément', 'éléments'),
      'division' => formatCount(
        items ?? 0,
        'région ou département',
        'régions ou départements',
      ),
      'city' => formatCount(
        items ?? 0,
        'commune ou ville',
        'communes ou villes',
      ),
      _ => level,
    },
].join(', ');

/// How often a source is read again, and when it was for the last time.
String formatReading(ProgressSource source) => [
  switch (source.readAt) {
    final day? => 'Lue le ${formatDay(day)}',
    null => 'Date de lecture inconnue',
  },
  switch (source.refreshDays) {
    null => 'édition fixe',
    1 => 'relue chaque jour',
    final days => 'relue tous les $days jours',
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
      return const Empty(
        'L’avancement n’est pas encore calculé : il l’est après chaque '
        'import de données.',
      );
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
              title: 'Pays',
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
                    ? 'Avancement des données par pays'
                    : formatNames(country.names),
                style: _title,
              ),
            ),
            Text(
              country == null
                  ? '${share.percent} % de ce que l’on veut savoir de chaque '
                        'pays est là : ${formatCount(value.expected, 'sujet', 'sujets')} '
                        'pour ${formatCount(value.countries.length, 'pays ou territoire', 'pays et territoires')}.'
                  : 'Il y a des données pour '
                        '${formatCount(share.known, 'sujet', 'sujets')} sur '
                        '${share.total}, dont ${share.recent} à jour.',
            ),
            _Bar(share, height: 14),
            const _Legend(),
          ],
        ),
        ButtonStrip(
          children: [
            if (country != null)
              ActionButton(
                label: 'Tous les pays',
                icon: Icons.arrow_back,
                variant: Variant.outlined,
                tone: Tone.neutral,
                onPressed: () => progress.choose(null),
              ),
            if (!wide)
              ActionButton(
                label: country == null ? 'Choisir un pays' : 'Autre pays',
                icon: Icons.search,
                variant: Variant.tonal,
                onPressed: () => showModal<void>(
                  context,
                  title: 'Choisir un pays',
                  maxWidth: 460,
                  builder: (context) => _Countries(
                    progress: progress,
                    value: value,
                    onChosen: () => Navigator.pop(context),
                  ),
                ),
              ),
            ShownButton(
              label: 'À compléter',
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
        Text(
          'Calculé après chaque import, à partir de ce qui est enregistré. '
          '« À faire » veut dire qu’aucune donnée n’est enregistrée, pas '
          'que l’information n’existe pas. Ce que beaucoup de pays n’ont '
          'jamais, comme un volcan, ne compte pas dans les pourcentages.',
          style: _small(context),
        ),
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
    if (!any) yield const Empty('Rien à compléter : tout est là et à jour.');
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
                              ? '${formatCount(found, 'sujet', 'sujets')} sur $topics'
                              : '${share.percent} %',
                          style: _bold.merge(_figures),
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
                    ? '${share.known} pays sur ${share.total}'
                    : formatCount(share.known, 'pays', 'pays'),
                style: _figures,
              ),
            ],
          ),
          if (topic.isExpected) _Bar(share, height: 6),
          Text(
            topic.countries == 0
                ? 'À faire : aucune donnée pour l’instant'
                : sentence(
                    [
                      if (topic.lastDay case final day?)
                        'Dernière donnée : ${formatLastDay(day)}',
                      ?_lastReading(value, topic.sources),
                      formatCount(topic.sources.length, 'source', 'sources'),
                    ].join(' · '),
                  ),
            style: _small(context),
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
  return last == null ? null : 'mis à jour le ${formatDay(last)}';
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
        'À faire',
        Icons.radio_button_unchecked,
        Tone.neutral,
      ),
      null => ('Rien de connu', Icons.remove, Tone.neutral),
      KnownTopic(isRecent: true) => ('À jour', Icons.check, Tone.success),
      _ => ('Ancien', Icons.history, Tone.warning),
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
                      style: _small(context),
                    ),
                    if (_lastReading(value, known.sources) case final reading?)
                      Text(sentence(reading), style: _small(context)),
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
                style: _bold,
              ),
              if (source.publisher.isNotEmpty) Text(source.name),
              _Reading(source),
              Text(
                source.license.isEmpty
                    ? 'Licence non renseignée'
                    : 'Licence : ${source.license}',
                style: _small(context),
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
      Text(formatReading(source), style: _small(context)),
      if (source.isLate)
        const Tag('En retard', icon: Icons.schedule, tone: Tone.warning),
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
          ('Sources en retard', late),
          (
            'Dernières mises à jour',
            read.where((source) => !source.isLate).take(_mostRead).toList(),
          ),
        ])
          if (sources.isNotEmpty) ...[
            Semantics(header: true, child: Text(title, style: _bold)),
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
          label: 'Rechercher un pays',
          value: _search,
          onChanged: (text) => setState(() => _search = text ?? ''),
        ),
        Align(
          alignment: Alignment.centerLeft,
          child: ActionButton(
            label: _leastFirst
                ? 'Tri : les moins avancés d’abord'
                : 'Tri : les plus avancés d’abord',
            icon: Icons.swap_vert,
            variant: Variant.plain,
            tone: Tone.neutral,
            size: ControlSize.small,
            onPressed: () => setState(() => _leastFirst = !_leastFirst),
          ),
        ),
        if (found.isEmpty) const Text('Aucun pays de ce nom.'),
        for (final country in found)
          ListRow(
            label: formatNames(country.names),
            detail: nameLanguageNote(country.names),
            selected: country.id == progress.country?.id,
            trailing: Text(
              '${Share(recent: country.recent, known: country.known, total: value.expected).percent} %',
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
          (palette.success, 'À jour'),
          (palette.warning, 'Ancien'),
          (palette.border, 'À faire'),
        ])
          Row(
            mainAxisSize: MainAxisSize.min,
            spacing: 6,
            children: [
              Container(width: 12, height: 12, color: colour),
              Text(name, style: _small(context)),
            ],
          ),
      ],
    );
  }
}
