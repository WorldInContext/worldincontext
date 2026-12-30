import 'dart:math';

import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'format.dart';
import 'icons.dart';
import 'parts.dart';
import 'race.dart';
import 'race_controller.dart';

/// The width under which the country that is followed comes below the race.
const _wide = 840.0;

/// How many countries are on the track.
const _places = 10;

/// `30 770 Md $ US`, `286 M de personnes`.
String formatRaceValue(num value, Indicator indicator) {
  final text = _short(value, indicator);
  final Unit(:name, :symbol) = indicator.unit;
  final large = text.endsWith('M') || text.endsWith('Md');
  return '$text\u00A0${symbol.isNotEmpty
      ? symbol
      : large
      ? 'de $name'
      : name}';
}

String _short(num value, Indicator indicator) =>
    formatLarge(value, decimals: indicator.decimals);

/// The countries ranked by one indicator, year after year.
class RaceView extends StatelessWidget {
  const RaceView({
    super.key,
    required this.race,
    required this.indicators,
    required this.mapOf,
  });

  final RaceController race;

  /// Those that can be ranked.
  final List<Indicator> indicators;

  /// Shows the map of a year. Null when it has none.
  final VoidCallback? Function(int year) mapOf;

  @override
  Widget build(BuildContext context) {
    final indicator = race.indicator;
    final value = race.race.value;
    if (race.race.error case final error?) {
      return Failure(error: error, onRetry: race.retry);
    }
    if (indicator == null) {
      return const Empty('Aucun indicateur ne permet de classer les pays.');
    }
    if (value == null) return const Waiting();
    final choice = Padding(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
      child: ButtonStrip(
        children: [
          ActionButton(
            label: indicator.name,
            icon: AppIcons.ofTheme(indicator.theme) ?? Icons.bar_chart,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: indicators.length < 2
                ? null
                : () => showModal<void>(
                    context,
                    title: 'Choisir un indicateur',
                    maxWidth: 460,
                    builder: (_) => IndicatorChoice(
                      indicators: indicators,
                      chosen: indicator,
                      onChosen: race.choose,
                    ),
                  ),
          ),
        ],
      ),
    );
    if (value.isEmpty) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          choice,
          const Empty('Aucun pays de cette carte n’a de chiffre.'),
        ],
      );
    }
    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= _wide;
        final followed = race.followed;
        final story = followed == null
            ? null
            : _Story(race: race, runner: followed, onMap: mapOf(race.year!));
        final track = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 12,
          children: [
            Text('Les valeurs les plus élevées, en ${indicator.unit.name}.'),
            _Track(race: race, wide: wide),
            if (!wide)
              if (story != null) ...[
                Text(formatNames(followed!.names), style: _title),
                story,
              ] else
                Align(
                  alignment: Alignment.centerLeft,
                  child: ActionButton(
                    label: 'Suivre un pays',
                    icon: Icons.search,
                    variant: Variant.tonal,
                    onPressed: () => showModal<void>(
                      context,
                      title: 'Suivre un pays',
                      maxWidth: 460,
                      builder: (context) => _Countries(
                        race: race,
                        onChosen: () => Navigator.pop(context),
                      ),
                    ),
                  ),
                ),
            _Notes(race: race),
          ],
        );
        final main = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            choice,
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: track,
              ),
            ),
            _Controls(race: race),
          ],
        );
        if (!wide) return main;
        return SplitLayout(
          breakpoint: _wide,
          main: main,
          side: Padding(
            padding: const EdgeInsets.all(12),
            child: Panel(
              title: followed == null
                  ? 'Classement de ${race.year}'
                  : formatNames(followed.names),
              scrollable: true,
              child: story ?? _Countries(race: race),
            ),
          ),
        );
      },
    );
  }
}

const _bold = TextStyle(fontWeight: FontWeight.w700);
const _title = TextStyle(fontSize: 18, fontWeight: FontWeight.w700);

TextStyle _laneStyle(BuildContext context) => DefaultTextStyle.of(context).style
    .copyWith(
      fontSize: 14,
      height: 1.15,
      fontFeatures: const [FontFeature.tabularFigures()],
    );

final _longest = Expando<String>();

/// The longest figure of the race: the bars keep the same scale from one year to the next.
String _longestOf(Race race, Indicator indicator) {
  if (_longest[race] case final known?) return known;
  var longest = '';
  for (final runner in race.contenders(_places)) {
    for (final year in runner.ranks.keys) {
      final text = _short(runner.valueIn(year)!, indicator);
      if (text.length > longest.length) longest = text;
    }
  }
  return _longest[race] = longest;
}

/// The first countries of the year, and the one that is followed if it is further.
class _Track extends StatelessWidget {
  const _Track({required this.race, required this.wide});

  final RaceController race;
  final bool wide;

  @override
  Widget build(BuildContext context) {
    final value = race.race.value!;
    final year = race.year!;
    final order = value.orderIn(year);
    final followed = race.followed;
    final followedPlace = followed == null ? -1 : order.indexOf(followed);
    final apart = followedPlace >= _places;
    final highest = order.isEmpty ? 0 : order.first.valueIn(year)!;
    final scaler = MediaQuery.textScalerOf(context);
    final height = max(48.0, scaler.scale(14) * 1.15 * 3);
    final still = MediaQuery.disableAnimationsOf(context);
    final duration = still
        ? Duration.zero
        : race.playing
        ? RaceController.step
        : const Duration(milliseconds: 350);
    final curve = race.playing ? Curves.linear : Curves.easeOut;
    final palette = ThemeTokens.of(context).palette;
    final painter = TextPainter(
      text: TextSpan(
        text: _longestOf(value, race.indicator!),
        style: _laneStyle(context),
      ),
      textDirection: TextDirection.ltr,
      textScaler: scaler,
    )..layout();
    final figureWidth = painter.width;
    painter.dispose();
    return SizedBox(
      // A line is kept for the one that is followed, whatever its rank that year.
      height: height * (followed == null ? _places : _places + 1) + 8,
      child: ClipRect(
        child: Stack(
          children: [
            if (wide)
              Positioned(
                right: 4,
                bottom: followed == null ? 0 : height + 8,
                child: ExcludeSemantics(
                  child: Text(
                    '$year',
                    textScaler: TextScaler.noScaling,
                    style: TextStyle(
                      fontSize: 96,
                      height: 1,
                      fontWeight: FontWeight.w700,
                      color: palette.border,
                    ),
                  ),
                ),
              ),
            for (final runner in {...value.contenders(_places), ?followed})
              () {
                final place = order.indexOf(runner);
                final shown =
                    place >= 0 && (place < _places || runner == followed);
                // The others wait under the last line, unseen.
                final line = !shown || place >= _places ? _places : place;
                return AnimatedPositioned(
                  key: ValueKey(runner.id),
                  duration: duration,
                  curve: curve,
                  left: 0,
                  right: 0,
                  top: line * height + (line == _places ? 8 : 0),
                  height: height,
                  child: IgnorePointer(
                    ignoring: !shown,
                    child: ExcludeSemantics(
                      excluding: !shown,
                      child: ExcludeFocus(
                        excluding: !shown,
                        child: AnimatedOpacity(
                          duration: duration,
                          opacity: shown ? 1 : 0,
                          child: _Lane(
                            race: race,
                            runner: runner,
                            rank: runner.ranks[year],
                            part: switch (runner.valueIn(year)) {
                              final value? when highest > 0 =>
                                (value / highest).clamp(0, 1).toDouble(),
                              _ => 0,
                            },
                            duration: duration,
                            curve: curve,
                            labelWidth: scaler.scale(wide ? 150 : 104),
                            figureWidth: figureWidth,
                          ),
                        ),
                      ),
                    ),
                  ),
                );
              }(),
            if (apart)
              Positioned(
                left: 0,
                right: 0,
                top: height * _places + 3,
                child: const Divider(height: 1),
              ),
          ],
        ),
      ),
    );
  }
}

/// A country, its bar and its figure.
class _Lane extends StatelessWidget {
  const _Lane({
    required this.race,
    required this.runner,
    required this.rank,
    required this.part,
    required this.duration,
    required this.curve,
    required this.labelWidth,
    required this.figureWidth,
  });

  final RaceController race;
  final Runner runner;
  final int? rank;

  /// Length of the bar, from 0 to 1.
  final double part;
  final Duration duration;
  final Curve curve;
  final double labelWidth;

  /// Kept after the longest bar.
  final double figureWidth;

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    final followed = runner == race.followed;
    final value = runner.valueIn(race.year!);
    final text = value == null ? '' : formatRaceValue(value, race.indicator!);
    final name = formatNames(runner.names);
    return Semantics(
      button: true,
      selected: followed,
      label: rank == null ? name : '$name, ${formatRank(rank!)}, $text',
      excludeSemantics: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: () => race.followCountry(followed ? null : runner.id),
        child: DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(8),
            color: followed ? palette.primary.withValues(alpha: 0.1) : null,
          ),
          child: DefaultTextStyle(
            style: _laneStyle(context),
            child: Row(
              spacing: 8,
              children: [
                SizedBox(
                  width: MediaQuery.textScalerOf(context).scale(26),
                  child: Text('${rank ?? ''}', textAlign: TextAlign.right),
                ),
                SizedBox(
                  width: labelWidth,
                  child: Text(
                    name,
                    // The end of a long name matters: « République populaire de Chine ».
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                ),
                Expanded(
                  child: LayoutBuilder(
                    builder: (context, constraints) => Row(
                      spacing: 8,
                      children: [
                        AnimatedContainer(
                          duration: duration,
                          curve: curve,
                          width: max(
                            3,
                            (constraints.maxWidth - 8 - figureWidth) * part,
                          ),
                          height: 24,
                          decoration: BoxDecoration(
                            color: followed
                                ? palette.primary
                                : Color.alphaBlend(
                                    palette.primary.withValues(alpha: 0.5),
                                    palette.surface,
                                  ),
                            borderRadius: const BorderRadius.horizontal(
                              right: Radius.circular(4),
                            ),
                          ),
                        ),
                        Expanded(
                          child: Text(
                            value == null ? '' : _short(value, race.indicator!),
                            maxLines: 1,
                            softWrap: false,
                            overflow: TextOverflow.visible,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Plays the race, or chooses a year.
class _Controls extends StatelessWidget {
  const _Controls({required this.race});

  final RaceController race;

  @override
  Widget build(BuildContext context) {
    final Race(:first, :last) = race.race.value!;
    final year = race.year!;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
      child: Row(
        spacing: 8,
        children: [
          ActionButton(
            label: race.playing
                ? 'Pause'
                : year >= last
                ? 'Rejouer'
                : 'Lire',
            icon: race.playing
                ? Icons.pause
                : year >= last
                ? Icons.replay
                : Icons.play_arrow,
            onPressed: first == last
                ? null
                : race.playing
                ? race.pause
                : race.play,
          ),
          Expanded(
            child: first == last
                ? const SizedBox.shrink()
                : Semantics(
                    label: 'Année',
                    child: Slider(
                      min: first.toDouble(),
                      max: last.toDouble(),
                      divisions: last - first,
                      value: year.toDouble(),
                      semanticFormatterCallback: (value) => '${value.round()}',
                      onChanged: (value) => race.goTo(value.round()),
                    ),
                  ),
          ),
          Text(
            '$year',
            style: const TextStyle(
              fontSize: 20,
              fontWeight: FontWeight.w700,
              fontFeatures: [FontFeature.tabularFigures()],
            ),
          ),
        ],
      ),
    );
  }
}

/// Every country with a figure that year, to choose one that is not among the first.
class _Countries extends StatefulWidget {
  const _Countries({required this.race, this.onChosen});

  final RaceController race;
  final VoidCallback? onChosen;

  @override
  State<_Countries> createState() => _CountriesState();
}

class _CountriesState extends State<_Countries> {
  String _search = '';

  @override
  Widget build(BuildContext context) {
    final race = widget.race;
    final year = race.year!;
    final all = race.race.value!.orderIn(year);
    final search = foldText(_search.trim());
    final found = [
      for (final runner in all)
        if (foldText(formatNames(runner.names)).contains(search)) runner,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 4,
      children: [
        Text(
          '${formatCount(all.length, 'pays a un chiffre', 'pays ont un chiffre')} '
          'en $year. Choisissez-en un pour suivre son rang.',
        ),
        if (all.length > 8)
          InputField(
            label: 'Rechercher un pays',
            value: _search,
            onChanged: (text) => setState(() => _search = text ?? ''),
          ),
        if (found.isEmpty) const Text('Aucun pays de ce nom.'),
        for (final runner in found)
          ListRow(
            label: formatNames(runner.names),
            detail: nameLanguageNote(runner.names),
            leading: SizedBox(
              width: MediaQuery.textScalerOf(context).scale(36),
              child: Text(formatRank(runner.ranks[year]!)),
            ),
            trailing: Text(_short(runner.valueIn(year)!, race.indicator!)),
            onTap: () {
              race.followCountry(runner.id);
              widget.onChosen?.call();
            },
          ),
      ],
    );
  }
}

/// The rank of the country that is followed, that year and through time.
class _Story extends StatelessWidget {
  const _Story({required this.race, required this.runner, required this.onMap});

  final RaceController race;
  final Runner runner;
  final VoidCallback? onMap;

  @override
  Widget build(BuildContext context) {
    final value = race.race.value!;
    final year = race.year!;
    final rank = runner.ranks[year];
    final Race(:first, :last) = value;
    final missing = last - first + 1 - runner.ranks.length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (rank == null)
          Text('Pas de chiffre en $year : ce pays ne court pas.')
        else ...[
          Text.rich(
            TextSpan(
              children: [
                TextSpan(
                  text: formatRank(rank),
                  style: const TextStyle(
                    fontSize: 28,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                TextSpan(
                  text:
                      '  en $year, sur ${formatCount(value.orderIn(year).length, 'pays', 'pays')}',
                ),
              ],
            ),
          ),
          Text(
            formatRaceValue(runner.valueIn(year)!, race.indicator!),
            style: _bold,
          ),
          if (runner.projected.contains(year))
            const Align(
              alignment: Alignment.centerLeft,
              child: Tag('Projection', tone: Tone.warning),
            ),
        ],
        if (runner.ranks.length > 1) ...[
          Text('Son rang de $first à $last', style: _bold),
          _RankLine(race: race, runner: runner),
          Text(rankStory(runner)),
        ],
        if (missing > 0)
          Text(
            'Sans chiffre pendant ${formatCount(missing, 'année', 'années')} '
            'de cette période.',
          ),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            if (onMap case final onMap?)
              ActionButton(
                label: 'Voir la carte de $year',
                icon: Icons.public,
                variant: Variant.outlined,
                size: ControlSize.small,
                onPressed: onMap,
              ),
            ActionButton(
              label: 'Ne plus suivre',
              variant: Variant.plain,
              tone: Tone.neutral,
              size: ControlSize.small,
              onPressed: () => race.followCountry(null),
            ),
          ],
        ),
      ],
    );
  }
}

/// `4e en 1960, 7e en 2025. Meilleur rang : 4e, pour la première fois en 1960.`
String rankStory(Runner runner) {
  final MapEntry(key: from, value: start) = runner.ranks.entries.first;
  final MapEntry(key: to, value: end) = runner.ranks.entries.last;
  final best = runner.ranks.values.reduce(min);
  final reached = runner.ranks.entries.firstWhere((one) => one.value == best);
  if (runner.ranks.values.every((rank) => rank == best)) {
    return 'Toujours ${formatRank(best)}, de $from à $to.';
  }
  return '${formatRank(start)} en $from, ${formatRank(end)} en $to. '
      'Meilleur rang : ${formatRank(best)}, pour la première fois en '
      '${reached.key}.';
}

/// The rank through time, the first at the top. Touching a year goes to it.
class _RankLine extends StatelessWidget {
  const _RankLine({required this.race, required this.runner});

  final RaceController race;
  final Runner runner;

  static const _left = 40.0;

  @override
  Widget build(BuildContext context) {
    final Race(:first, :last) = race.race.value!;
    final palette = ThemeTokens.of(context).palette;
    return LayoutBuilder(
      builder: (context, constraints) {
        final width = constraints.maxWidth;
        void goTo(Offset position) => race.goTo(
          (first + (position.dx - _left) / (width - _left - 8) * (last - first))
              .round()
              .clamp(first, last),
        );
        return Semantics(
          image: true,
          label: 'Courbe du rang. ${rankStory(runner)}',
          excludeSemantics: true,
          child: MouseRegion(
            cursor: SystemMouseCursors.click,
            child: GestureDetector(
              onTapDown: (details) => goTo(details.localPosition),
              onHorizontalDragUpdate: (details) => goTo(details.localPosition),
              child: CustomPaint(
                size: Size(width, 200),
                painter: _RankPainter(
                  ranks: runner.ranks,
                  first: first,
                  last: last,
                  year: race.year!,
                  line: palette.primary,
                  grid: palette.border,
                  text: palette.mutedText,
                  surface: palette.surface,
                  style: DefaultTextStyle.of(context).style,
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

class _RankPainter extends CustomPainter {
  const _RankPainter({
    required this.ranks,
    required this.first,
    required this.last,
    required this.year,
    required this.line,
    required this.grid,
    required this.text,
    required this.surface,
    required this.style,
  });

  final Map<int, int> ranks;
  final int first, last, year;
  final Color line, grid, text, surface;
  final TextStyle style;

  @override
  void paint(Canvas canvas, Size size) {
    // Never fewer than eight places: one place lost must not look like a fall.
    final lowest = max(8, ranks.values.reduce(max));
    final bottom = size.height - 24;
    double x(int year) =>
        _RankLine._left +
        (year - first) /
            max(1, last - first) *
            (size.width - _RankLine._left - 8);
    double y(num rank) => 10 + (rank - 1) / (lowest - 1) * (bottom - 18);

    void write(String label, Offset Function(Size size) place) {
      final painter = TextPainter(
        text: TextSpan(
          text: label,
          style: style.copyWith(fontSize: 12, color: text),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      painter.paint(canvas, place(painter.size));
      painter.dispose();
    }

    for (final rank in {1, (lowest + 1) ~/ 2, lowest}) {
      canvas.drawLine(
        Offset(_RankLine._left, y(rank)),
        Offset(size.width - 8, y(rank)),
        Paint()..color = grid,
      );
      write(
        formatRank(rank),
        (label) => Offset(
          _RankLine._left - 8 - label.width,
          y(rank) - label.height / 2,
        ),
      );
    }
    write('$first', (label) => Offset(_RankLine._left, bottom + 4));
    write('$last', (label) => Offset(size.width - 8 - label.width, bottom + 4));
    canvas.drawLine(
      Offset(x(year), 4),
      Offset(x(year), bottom),
      Paint()..color = text,
    );
    final path = Path();
    int? before;
    for (final MapEntry(key: year, value: rank) in ranks.entries) {
      // A year without a figure breaks the line.
      if (before == year - 1) {
        path.lineTo(x(year), y(rank));
      } else {
        path.moveTo(x(year), y(rank));
        canvas.drawCircle(Offset(x(year), y(rank)), 1, Paint()..color = line);
      }
      before = year;
    }
    canvas.drawPath(
      path,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..strokeJoin = StrokeJoin.round
        ..color = line,
    );
    if (ranks[year] case final rank?) {
      final place = Offset(x(year), y(rank));
      canvas
        ..drawCircle(place, 7, Paint()..color = surface)
        ..drawCircle(place, 5, Paint()..color = line);
    }
  }

  @override
  bool shouldRepaint(_RankPainter old) =>
      old.ranks != ranks ||
      old.year != year ||
      old.line != line ||
      old.grid != grid ||
      old.text != text ||
      old.surface != surface ||
      old.style != style;
}

/// What the ranking says, what it does not, and where it comes from.
class _Notes extends StatelessWidget {
  const _Notes({required this.race});

  final RaceController race;

  @override
  Widget build(BuildContext context) {
    final indicator = race.indicator!;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 8,
      children: [
        if (indicator.definition.isNotEmpty) Text(indicator.definition),
        Text(
          'Les pays sont ceux de la carte au ${formatDay(race.at!)}, même pour '
          'les années où ils n’existaient pas encore. Un pays sans chiffre une '
          'année ne court pas cette année-là.',
        ),
        for (final source in race.race.value!.sources)
          Wrap(
            spacing: 8,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                'Source : ${source.publisher}, ${source.name}. '
                '${source.license.isEmpty ? 'Licence non renseignée' : 'Licence : ${source.license}'}.',
              ),
              SourceLink(source.url),
            ],
          ),
      ],
    );
  }
}
