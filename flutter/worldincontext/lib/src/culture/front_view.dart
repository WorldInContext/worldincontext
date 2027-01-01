import 'dart:math';

import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:intl/intl.dart' show DateFormat, toBeginningOfSentenceCase;
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../format.dart';
import '../freshness.dart';
import 'front_controller.dart';
import '../parts.dart';
import '../politics/politics_api.dart';
import '../politics/politics_view.dart';

/// The width under which everything is in one column.
const _wide = 840.0;

/// How many figures of the country are given.
const _mostFigures = 4;

/// News listed. All of them are with the events, on the map.
const _mostNews = 12;

/// What mattered on a day: the main ballot, how it came to it, and the rest of the world.
///
/// It only tells what the sources say. The page writes no opinion and guesses no reason.
class FrontView extends StatelessWidget {
  const FrontView({
    super.key,
    required this.front,
    required this.indicators,
    required this.cursor,
    required this.onBallot,
    required this.onEvent,
    required this.onRace,
  });

  final FrontController front;
  final List<Indicator> indicators;

  /// Chooses the day.
  final Widget cursor;

  /// Shows a ballot seat by seat.
  final ValueChanged<FrontBallot> onBallot;

  /// Shows an event on the map.
  final ValueChanged<WorldEvent> onEvent;

  /// Shows the rank of a country.
  final ValueChanged<String> onRace;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Expanded(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 1160),
              child: LayoutBuilder(
                builder: (context, constraints) =>
                    _page(context, constraints.maxWidth),
              ),
            ),
          ),
        ),
      ),
      cursor,
    ],
  );

  Widget _page(BuildContext context, double width) {
    final error = front.front.error ?? front.events.error;
    if (error != null) return Failure(error: error, onRetry: front.retry);
    final page = front.front.value;
    final events = front.events.value;
    if (page == null || events == null) return const Waiting();
    final news = [
      // The latest first: nobody has told the last day yet, or nothing happened.
      for (final event in events.events.reversed)
        if (event.isNews) event,
    ];
    final main = mainEvents([
      for (final event in events.events)
        if (!event.isNews) event,
    ], front.day);
    final lead = page.lead;
    if (lead == null && main.isEmpty && news.isEmpty) {
      return Empty(
        'Aucun vote ni événement connu autour du ${formatDay(front.day)}.',
      );
    }
    final wide = width >= _wide;
    // Without a ballot, what the news tells of that week, or else what was going on.
    final event = lead == null ? news.firstOrNull ?? main.first : null;
    final story = event != null
        ? _EventStory(event: event, day: front.day, wide: wide, onOpen: onEvent)
        : _BallotStory(story: lead!, wide: wide, onOpen: onBallot);
    final others = main.where((one) => one != event);
    final week = news.where((one) => one != event);
    final world = others.isEmpty
        ? null
        : _Section(
            title: lead == null ? 'Aussi à cette date' : 'Dans le monde',
            children: [
              for (final event in others)
                _Line(
                  title: event.title,
                  detail: _eventDetail(event),
                  onTap: () => onEvent(event),
                ),
            ],
          );
    final told = week.isEmpty
        ? null
        : _Section(
            title: 'L’actualité de la semaine',
            children: [
              for (final event in week.take(_mostNews))
                _Line(
                  title: event.title,
                  detail: _newsDetail(event),
                  onTap: () => onEvent(event),
                ),
            ],
          );
    // Beside the headline.
    final aside = lead == null
        ? world
        : _figures(context, front.profile.value, lead.territoryId);
    final sections = [
      ?told,
      if (lead != null && lead.before.isNotEmpty)
        _Section(
          title: 'Comment on en est arrivé là',
          children: [
            for (final ballot in lead.before)
              _BallotLine(
                ballot: ballot,
                // A motion has its own authors; a text keeps its name.
                named: ballot.isCensure,
                onOpen: onBallot,
              ),
            Text(
              lead.ballot.isCensure
                  ? 'Les motions de censure du dernier mois.'
                  : 'Les votes sur le même texte, retrouvés par son titre. Il '
                        'peut en manquer.',
              style: mutedStyle(context, 13),
            ),
          ],
        ),
      if (lead?.changes case final changes?) _changes(context, lead!, changes),
      if (page.others.isNotEmpty)
        _Section(
          title: 'Aussi cette semaine',
          children: [
            for (final ballot in page.others)
              _BallotLine(ballot: ballot, named: true, onOpen: onBallot),
          ],
        ),
      if (lead != null) ?world,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 20,
      children: [
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              toBeginningOfSentenceCase(
                '${DateFormat('EEEE', 'fr').format(front.day)} '
                '${formatDay(front.day)}',
              ),
              style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            const _Rule(),
          ],
        ),
        if (wide && aside != null)
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 32,
            children: [
              Expanded(child: story),
              SizedBox(width: lead == null ? 360 : 260, child: aside),
            ],
          )
        else ...[
          story,
          ?aside,
        ],
        if (sections.isNotEmpty) ...[
          const _Rule(),
          _Columns(count: max(1, min(3, width ~/ 330)), children: sections),
        ],
        Text(
          [
            if (page.sources.isNotEmpty)
              'Votes : ${[for (final source in page.sources) source.license.isEmpty ? source.publisher : '${source.publisher} (${source.license})'].join(', ')}.',
            if (main.isNotEmpty) 'Événements : ${_sources(events, main)}.',
            if (news.isNotEmpty) 'Actualité : ${_sources(events, news)}.',
            if (lead != null)
              'Le vote mis en avant est choisi par une règle : une motion de '
                  'censure, puis un scrutin solennel, puis le texte qui a réuni '
                  'le plus de votants.',
          ].join(' '),
          style: mutedStyle(context, 13),
        ),
        ...freshnessNotes([for (final source in page.sources) source.code]),
        ...freshnessNotes([
          for (final event in [...main, ...news]) event.source,
        ]),
      ],
    );
  }

  /// The first figures of the country. Null while they are not known.
  Widget? _figures(BuildContext context, Profile? profile, String id) {
    if (profile == null) return null;
    final known = [
      for (final one in profile.indicators)
        if (indicators.where((i) => i.code == one.indicator).firstOrNull
            case final indicator?)
          if (one.totals.firstOrNull case final figure?
              when figure.value != null)
            (indicator, figure),
    ];
    if (known.isEmpty) return null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 12,
      children: [
        Text('${formatNames(profile.names)} en chiffres', style: _heading),
        for (final (indicator, figure) in known.take(_mostFigures))
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                formatLarge(
                  num.parse(figure.value!),
                  decimals: indicator.decimals,
                ),
                style: const TextStyle(
                  fontSize: 30,
                  height: 1.2,
                  fontWeight: FontWeight.w700,
                ),
              ),
              Text(
                '${indicator.name}, en ${figure.unit.name}, '
                '${formatPeriod(figure.period)}',
                style: mutedStyle(context, 13),
              ),
            ],
          ),
        ActionButton(
          label: 'Son rang dans le monde',
          icon: Icons.leaderboard_outlined,
          variant: Variant.outlined,
          size: ControlSize.small,
          onPressed: () => onRace(id),
        ),
      ],
    );
  }

  Widget _changes(BuildContext context, Story story, VoteChanges changes) {
    final first = story.before.firstWhere((one) => one.id == changes.since);
    final moved = changes.people - changes.same;
    return _Section(
      title: 'Qui a changé de vote ?',
      children: [
        Text(
          '${formatCount(changes.people, 'personne a voté', 'personnes ont voté')} '
          'le ${formatDay(first.day)} et le ${formatDay(story.ballot.day)}. '
          '${moved == 0 ? 'Toutes ont fait le même choix.' : '${formatNumber('${changes.same}')} ont fait le même choix, ${formatNumber('$moved')} un autre.'}',
        ),
        for (final (:was, :became, :people) in changes.moves)
          Row(
            children: [
              Expanded(child: Text('${_from(was)} ${_to(became)}')),
              Text('$people', style: bold),
            ],
          ),
      ],
    );
  }
}

String _from(String position) => switch (position) {
  'for' => 'De pour',
  'against' => 'De contre',
  _ => 'D’abstention',
};

String _to(String position) => switch (position) {
  'for' => 'à pour',
  'against' => 'à contre',
  _ => 'à abstention',
};

const _heading = TextStyle(fontSize: 18, fontWeight: FontWeight.w700);

/// `Adoption : proposition de loi relative à…`. The title of the chamber stays in its words.
String formatHeadline(FrontBallot ballot) => switch (ballot.outcome) {
  'adopted' => 'Adoption : ${ballot.subject}',
  'rejected' => 'Rejet : ${ballot.subject}',
  _ => toBeginningOfSentenceCase(ballot.subject),
};

/// What the numbers say, in a sentence or two.
String formatStory(Story story) {
  final FrontBallot(:tally, :required, :isCensure) = story.ballot;
  final Tally(:votesFor, :against, :abstentions) = tally;
  final sentences = <String>[];
  if (isCensure && votesFor != null) {
    sentences.add(
      required == null
          ? '${formatCount(votesFor, 'voix', 'voix')} pour la censure.'
          : '${formatCount(votesFor, 'voix', 'voix')} pour la censure, il en '
                'fallait ${formatNumber('$required')}.',
    );
  } else if (votesFor != null && against != null) {
    final counts = [
      '${formatCount(votesFor, 'voix', 'voix')} pour',
      '${formatNumber('$against')} contre',
      if (abstentions != null)
        formatCount(abstentions, 'abstention', 'abstentions'),
    ];
    sentences.add('${counts.join(', ')}.');
  } else {
    sentences.add('Le décompte n’est pas publié.');
  }
  final first = story.before
      .where((one) => !isCensure && one.chamber == story.ballot.chamber)
      .firstOrNull;
  if (first?.tally case Tally(votesFor: final before?, against: final facing?)
      when votesFor != null && against != null) {
    final (then, now) = (before - facing, votesFor - against);
    if (then > 0 && now > 0 && then != now) {
      sentences.add(
        'L’avance des pour est passée de ${formatNumber('$then')} à '
        '${formatNumber('$now')} voix depuis le ${formatDay(first!.day)}.',
      );
    }
  }
  return sentences.join(' ');
}

String _where(FrontBallot ballot, {bool day = true}) => [
  ballot.chamberName,
  if (ballot.stage.isNotEmpty) ballot.stage,
  if (day) formatDay(ballot.day),
].join(', ');

/// With their licences: the news is in the words of its source.
String _sources(Events events, List<WorldEvent> shown) => [
  for (final source in events.sources)
    if (shown.any((event) => event.source == source.code))
      source.license.isEmpty
          ? source.name
          : '${source.name} (${source.license})',
].join(', ');

/// When and where it happened.
String _newsDetail(WorldEvent event) => [
  formatEventPeriod(event.period),
  for (final place in event.places)
    if (place.name.isNotEmpty) place.name,
].join(', ');

String _eventDetail(WorldEvent event) => [
  '${event.category}, ${formatEventPeriod(event.period)}',
  // Nothing is said of the deaths of a treaty, or when they are not known.
  if (event.deaths != null || event.deathsBelow != null) formatDeaths(event),
].join(' · ');

class _Rule extends StatelessWidget {
  const _Rule();

  @override
  Widget build(BuildContext context) => Container(
    height: 2,
    width: double.infinity,
    color: ThemeTokens.of(context).palette.text,
  );
}

/// The headline and what is under it.
class _Headline extends StatelessWidget {
  const _Headline({
    required this.above,
    required this.title,
    required this.text,
    required this.wide,
    required this.children,
  });

  final String above, title, text;
  final bool wide;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 12,
    children: [
      Muted(above, size: 13),
      Semantics(
        header: true,
        child: Text(
          title,
          style: TextStyle(
            // The title of a law can be very long.
            fontSize: (wide ? 40 : 28) * (title.length > 120 ? 0.7 : 1),
            height: 1.12,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      Text(text, style: const TextStyle(fontSize: 18, height: 1.4)),
      ...children,
    ],
  );
}

class _BallotStory extends StatelessWidget {
  const _BallotStory({
    required this.story,
    required this.wide,
    required this.onOpen,
  });

  final Story story;
  final bool wide;
  final ValueChanged<FrontBallot> onOpen;

  @override
  Widget build(BuildContext context) => _Headline(
    above: _where(story.ballot),
    title: formatHeadline(story.ballot),
    text: formatStory(story),
    wide: wide,
    children: [
      _VoteBar(story.ballot, height: 24),
      if (!story.ballot.isCensure && story.ballot.tally.votesFor != null)
        const _Legend(),
      ActionButton(
        label: 'Voir le vote siège par siège',
        icon: Icons.how_to_vote_outlined,
        variant: Variant.tonal,
        onPressed: () => onOpen(story.ballot),
      ),
    ],
  );
}

class _EventStory extends StatelessWidget {
  const _EventStory({
    required this.event,
    required this.day,
    required this.wide,
    required this.onOpen,
  });

  final WorldEvent event;

  /// The day of the page: the event starts then, was going on, or is from the week before.
  final DateTime day;
  final bool wide;
  final ValueChanged<WorldEvent> onOpen;

  @override
  Widget build(BuildContext context) => _Headline(
    above: switch (event) {
      _ when startsOn(event, day) => 'Dans le monde, ce jour-là',
      _ when event.isNews => 'Dans le monde, cette semaine',
      _ => 'Dans le monde, en cours',
    },
    title: event.title,
    text: '${_eventDetail(event)}.',
    wide: wide,
    children: [
      ActionButton(
        label: 'Voir sur la carte',
        icon: Icons.public,
        variant: Variant.tonal,
        onPressed: () => onOpen(event),
      ),
    ],
  );
}

/// The votes for, the abstentions and the votes against, or the votes for a censure among those
/// that it needs. Nothing without the numbers.
class _VoteBar extends StatelessWidget {
  const _VoteBar(this.ballot, {this.height = 14});

  final FrontBallot ballot;
  final double height;

  @override
  Widget build(BuildContext context) {
    final FrontBallot(:tally, :required) = ballot;
    final empty = ThemeTokens.of(context).palette.border;
    final parts = [
      (tally.votesFor, voteColours['for']!),
      if (ballot.isCensure)
        (
          required == null ? null : max(0, required - (tally.votesFor ?? 0)),
          empty,
        )
      else ...[
        (tally.abstentions, voteColours['abstention']!),
        (tally.against, voteColours['against']!),
      ],
    ];
    if (tally.votesFor == null || parts.last.$1 == null) {
      return const SizedBox.shrink();
    }
    // The numbers are written beside.
    return ExcludeSemantics(
      child: SizedBox(
        height: height,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 2,
          children: [
            for (final (count, colour) in parts)
              if (count != null && count > 0)
                Expanded(
                  flex: count,
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      color: colour,
                      borderRadius: BorderRadius.circular(2),
                    ),
                  ),
                ),
          ],
        ),
      ),
    );
  }
}

/// The colours of the bars of the whole page.
class _Legend extends StatelessWidget {
  const _Legend();

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 16,
    children: [
      for (final (position, name) in const [
        ('for', 'Pour'),
        ('abstention', 'Abstention'),
        ('against', 'Contre'),
      ])
        Row(
          mainAxisSize: MainAxisSize.min,
          spacing: 6,
          children: [
            Container(width: 12, height: 12, color: voteColours[position]),
            Muted(name, size: 13),
          ],
        ),
    ],
  );
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 12,
    children: [
      Semantics(header: true, child: Text(title, style: _heading)),
      ...children,
    ],
  );
}

/// Sections side by side, in as many columns as fit.
class _Columns extends StatelessWidget {
  const _Columns({required this.count, required this.children});

  final int count;
  final List<Widget> children;

  /// The fourth section of three columns goes under the second one, that is the shortest.
  int _column(int index) => count == 3 && index == 3 ? 1 : index % count;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 28,
    children: [
      for (var column = 0; column < min(count, children.length); column++)
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 24,
            children: [
              for (final (index, child) in children.indexed)
                if (_column(index) == column) child,
            ],
          ),
        ),
    ],
  );
}

/// Something to open, with a line above.
class _Line extends StatelessWidget {
  const _Line({
    required this.title,
    required this.detail,
    required this.onTap,
    this.bar,
  });

  final String title, detail;
  final Widget? bar;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const Divider(height: 1),
      InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 4,
              children: [
                Text(title, style: bold),
                Muted(detail, size: 13),
                ?bar,
              ],
            ),
          ),
        ),
      ),
    ],
  );
}

class _BallotLine extends StatelessWidget {
  const _BallotLine({
    required this.ballot,
    required this.named,
    required this.onOpen,
  });

  final FrontBallot ballot;

  /// Whether the text is named. Otherwise, the line is only about its stage.
  final bool named;
  final ValueChanged<FrontBallot> onOpen;

  @override
  Widget build(BuildContext context) {
    final outcome = switch (ballot.outcome) {
      'adopted' => 'Adoption',
      'rejected' => 'Rejet',
      _ => 'Vote',
    };
    final votes = ballot.isCensure
        ? switch ((ballot.tally.votesFor, ballot.required)) {
            (final votes?, final required?) =>
              '$votes voix sur les $required nécessaires',
            _ => tallyLabel(ballot.tally),
          }
        : tallyLabel(ballot.tally);
    return _Line(
      title: named ? formatHeadline(ballot) : '$outcome, ${_where(ballot)}',
      detail: named ? '${_where(ballot)}. $votes' : votes,
      bar: _VoteBar(ballot),
      onTap: () => onOpen(ballot),
    );
  }
}
