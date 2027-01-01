import 'dart:math';

import 'package:flutter/gestures.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../address.dart';
import '../format.dart';
import '../freshness.dart';
import 'hemicycle_controller.dart';
import 'hemicycle_seats.dart';
import '../parts.dart';
import '../sharing.dart';
import 'politics_api.dart';
import 'politics_view.dart';

/// The width under which the ballots come below the seats.
const _wide = 840.0;

/// A ballot seat by seat, and the others of the same day.
class HemicycleView extends StatelessWidget {
  const HemicycleView({
    super.key,
    required this.hemicycle,
    required this.api,
    required this.cursor,
    required this.onDay,
  });

  final HemicycleController hemicycle;
  final PoliticsApi api;

  /// Chooses the day.
  final Widget cursor;
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final wide = constraints.maxWidth >= _wide;
      final stage = _Stage(hemicycle: hemicycle, api: api);
      final ballots = _Ballots(hemicycle: hemicycle, onDay: onDay);
      final main = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (hemicycle.chamber != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
              child: _Choices(hemicycle: hemicycle),
            ),
          Expanded(
            child: SingleChildScrollView(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: wide
                  ? stage
                  : Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      spacing: 16,
                      children: [
                        stage,
                        if (hemicycle.chamber case final chamber?)
                          Text(
                            'Scrutins du ${formatDay(chamber.day)}',
                            style: bold,
                          ),
                        ballots,
                      ],
                    ),
            ),
          ),
          cursor,
        ],
      );
      if (!wide) return main;
      return SplitLayout(
        breakpoint: _wide,
        main: main,
        side: Padding(
          padding: const EdgeInsets.all(12),
          child: Panel(
            title: switch (hemicycle.chamber) {
              null => 'Scrutins',
              final chamber => 'Scrutins du ${formatDay(chamber.day)}',
            },
            scrollable: true,
            child: ballots,
          ),
        ),
      );
    },
  );
}

class _Choices extends StatelessWidget {
  const _Choices({required this.hemicycle});

  final HemicycleController hemicycle;

  @override
  Widget build(BuildContext context) => ButtonStrip(
    children: [
      for (final chamber in hemicycle.chambers.value!)
        ShownButton(
          label: chamber.name,
          shown: chamber.code == hemicycle.chamber!.code,
          onPressed: () => hemicycle.chooseChamber(chamber.code),
        ),
      const SizedBox(width: 8),
      ShownButton(
        label: 'Par vote',
        shown: !hemicycle.byGroup,
        onPressed: () => hemicycle.colour(byGroup: false),
      ),
      ShownButton(
        label: 'Par groupe',
        shown: hemicycle.byGroup,
        onPressed: () => hemicycle.colour(byGroup: true),
      ),
    ],
  );
}

/// The other ballots of the day, and the days around.
class _Ballots extends StatelessWidget {
  const _Ballots({required this.hemicycle, required this.onDay});

  final HemicycleController hemicycle;
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) {
    final chamber = hemicycle.chamber;
    if (chamber == null) return const SizedBox.shrink();
    Widget step(String label, IconData icon, DateTime? day) => ActionButton(
      label: label,
      icon: icon,
      variant: Variant.outlined,
      tone: Tone.neutral,
      size: ControlSize.small,
      onPressed: day == null ? null : () => onDay(day),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 4,
      children: [
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            step('Jour précédent', Icons.chevron_left, chamber.previousDay),
            step('Jour suivant', Icons.chevron_right, chamber.nextDay),
          ],
        ),
        for (final ballot in chamber.ballots)
          ListRow(
            label: ballot.title,
            detail: tallyLabel(ballot.tally),
            trailing: OutcomeTag(ballot.outcome),
            selected: ballot.id == hemicycle.openId,
            onTap: () => hemicycle.open(ballot.id),
          ),
      ],
    );
  }
}

/// The ballot that is open.
class _Stage extends StatelessWidget {
  const _Stage({required this.hemicycle, required this.api});

  final HemicycleController hemicycle;
  final PoliticsApi api;

  @override
  Widget build(BuildContext context) {
    final error = hemicycle.chambers.error ?? hemicycle.ballot.error;
    if (error != null) {
      return Failure(error: error, onRetry: hemicycle.retry);
    }
    if (hemicycle.chambers.value != null && hemicycle.chamber == null) {
      return const Empty('Aucun scrutin connu à cette date.');
    }
    final ballot = hemicycle.ballot.value;
    if (ballot == null) return const Waiting();
    return _BallotSeats(hemicycle: hemicycle, api: api, ballot: ballot);
  }
}

class _BallotSeats extends StatefulWidget {
  const _BallotSeats({
    required this.hemicycle,
    required this.api,
    required this.ballot,
  });

  final HemicycleController hemicycle;
  final PoliticsApi api;
  final Ballot ballot;

  @override
  State<_BallotSeats> createState() => _BallotSeatsState();
}

class _BallotSeatsState extends State<_BallotSeats> {
  late List<Seat> _seats = seatsOf(widget.ballot);
  late SeatPlan _plan = _planOf(widget.ballot);

  SeatPlan _planOf(Ballot ballot) => SeatPlan(
    _seats.length,
    RoomLayout.read(ballot.layout) ?? RoomLayout.semicircle,
  );

  /// The seat under the mouse, or the last one touched.
  int? _pointed;

  @override
  void didUpdateWidget(_BallotSeats old) {
    super.didUpdateWidget(old);
    if (old.ballot == widget.ballot) return;
    _seats = seatsOf(widget.ballot);
    _plan = _planOf(widget.ballot);
    _pointed = null;
  }

  /// The one of the person who is followed.
  int? get _followed {
    final person = widget.hemicycle.followed;
    if (person == null) return null;
    final index = _seats.indexWhere(
      (seat) =>
          seat.vote?.code == person.code && seat.vote?.scheme == person.scheme,
    );
    return index < 0 ? null : index;
  }

  @override
  Widget build(BuildContext context) {
    final _BallotSeats(:hemicycle, :api, :ballot) = widget;
    final Ballot(:summary) = ballot;
    final empty = _seats.any((seat) => seat.position.isEmpty);
    final layout = RoomLayout.read(ballot.layout);
    final ordered = ballot.groups.any((group) => group.place != null);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Text(
          summary.title,
          style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
        ),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            OutcomeTag(summary.outcome),
            Tag(formatDay(ballot.heldOn)),
            Text(tallyLabel(summary.tally)),
            ActionButton(
              label: 'Tout le détail',
              icon: Icons.list,
              variant: Variant.tonal,
              size: ControlSize.small,
              onPressed: () => showModal<void>(
                context,
                title: summary.number == null
                    ? 'Scrutin'
                    : 'Scrutin n° ${summary.number}',
                name: WindowAddress.ballot(summary.id),
                maxWidth: 720,
                headerActions: const [ShareButton(iconOnly: true)],
                builder: (_) =>
                    BallotView(api: api, ballot: ballot, day: hemicycle.day),
              ),
            ),
          ],
        ),
        if (_seats.isEmpty)
          const Empty('La source ne publie pas les votes de ce scrutin.')
        else ...[
          _Room(
            seats: _seats,
            plan: _plan,
            name: layout == RoomLayout.semicircle ? 'Hémicycle' : 'Salle',
            byGroup: hemicycle.byGroup,
            tally: summary.tally,
            required: ballot.required,
            marked: _pointed ?? _followed,
            onPointed: (index) => setState(() => _pointed = index),
            onTap: (index) {
              hemicycle.followPerson(_seats[index].vote);
              setState(() => _pointed = index);
            },
          ),
          _Who(
            hemicycle: hemicycle,
            api: api,
            seat: switch (_pointed ?? _followed) {
              null => null,
              final index => _seats[index],
            },
          ),
          _Legend(ballot: ballot, seats: _seats, byGroup: hemicycle.byGroup),
          if (ballot.detail == 'dissenters')
            const Text(
              'La source ne nomme que les personnes qui n’ont pas suivi leur '
              'groupe. Les autres sièges sont sans nom.',
            ),
          if (ballot.detail == 'full' && !_namesMatch(ballot))
            const Text(
              'Le total officiel et la liste des noms diffèrent un peu dans la '
              'source.',
            ),
          if (empty)
            Text(
              summary.tally.votesFor != null && summary.tally.against == null
                  ? 'Seules les voix pour sont comptées dans ce scrutin. Un '
                        'siège vide ne dit donc pas que la personne était '
                        'contre.'
                  : 'Un siège vide ne dit pas pourquoi : la personne pouvait '
                        'être excusée, en mission ou en commission.',
            ),
          if (hemicycle.byGroup &&
              ballot.groups.any((group) => group.color == null))
            const Text(
              'En gris, les groupes dont la source ne donne pas la couleur.',
            ),
          if (layout == null)
            const Text(
              'La forme de la salle n’est pas connue : les sièges sont '
              'dessinés en demi-cercle.',
            ),
          Text(
            ordered
                ? 'Les groupes sont rangés comme dans la salle'
                      '${layout == RoomLayout.semicircle ? ', de gauche à droite' : ''}. '
                      'Ce n’est pas la place exacte de chaque personne.'
                : 'La source ne dit pas où siègent les groupes : ils sont '
                      'rangés du plus grand au plus petit.',
          ),
          Text('Source : ${ballot.publisher}. Licence : ${ballot.license}'),
          FreshnessNote(ballot.summary.source, topic: ballotsTopic),
        ],
      ],
    );
  }
}

/// Whether as many people are named on each side as were counted.
bool _namesMatch(Ballot ballot) {
  final Tally(:votesFor, :against, :abstentions) = ballot.summary.tally;
  int named(String position) =>
      ballot.votes.where((vote) => vote.position == position).length;
  // Where abstentions are not counted, they are votes on both sides.
  final both = abstentions == null ? named('abstention') : 0;
  bool match(String position, int? counted) =>
      counted == null || counted == named(position) + both;
  return match('for', votesFor) && match('against', against);
}

class _Room extends StatelessWidget {
  const _Room({
    required this.seats,
    required this.plan,
    required this.name,
    required this.byGroup,
    required this.tally,
    required this.required,
    required this.marked,
    required this.onPointed,
    required this.onTap,
  });

  final List<Seat> seats;
  final SeatPlan plan;

  /// What the room is called.
  final String name;
  final bool byGroup;
  final Tally tally;

  /// Votes needed to adopt, if published.
  final int? required;

  /// The seat to show among the others.
  final int? marked;
  final ValueChanged<int?> onPointed;
  final ValueChanged<int> onTap;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final screen = MediaQuery.sizeOf(context).height;
      final room = plan.bounds.inflate(plan.radius);
      // The legend must stay close, whatever the width and the shape.
      final most = screen * min(0.85, 0.6 * room.width / room.height);
      final width = min(constraints.maxWidth, max(280, most));
      final radius = width / room.width;
      final centre = -room.topLeft * radius;
      final size = Size(width.toDouble(), room.height * radius + 2);
      final middle = Rect.fromPoints(
        centre + plan.middle.topLeft * radius,
        centre + plan.middle.bottomRight * radius,
      );

      int? seatAt(Offset position) {
        int? nearest;
        var least = max(12.0, plan.radius * radius * 1.6);
        for (final (index, place) in plan.places.indexed) {
          final distance = (centre + place * radius - position).distance;
          if (distance < least) {
            least = distance;
            nearest = index;
          }
        }
        return nearest;
      }

      final palette = ThemeTokens.of(context).palette;
      final counts = switch (tally) {
        Tally(:final votesFor?, :final against?) => (
          '$votesFor – $against',
          'pour – contre',
        ),
        Tally(:final votesFor?) when required != null => (
          '$votesFor / $required',
          'voix pour / voix nécessaires',
        ),
        Tally(:final votesFor?) => ('$votesFor', 'voix pour'),
        _ => null,
      };
      return Center(
        child: Semantics(
          image: true,
          label:
              '$name de ${seats.length} sièges. ${tallyLabel(tally)}. '
              'Tout le détail donne les mêmes votes.',
          excludeSemantics: true,
          child: MouseRegion(
            cursor: SystemMouseCursors.click,
            onHover: (event) => onPointed(seatAt(event.localPosition)),
            onExit: (_) => onPointed(null),
            child: GestureDetector(
              supportedDevices: PointerDeviceKind.values.toSet(),
              onTapUp: (details) {
                if (seatAt(details.localPosition) case final index?) {
                  onTap(index);
                }
              },
              child: CustomPaint(
                size: size,
                painter: _SeatsPainter(
                  seats: seats,
                  plan: plan,
                  byGroup: byGroup,
                  marked: marked,
                  centre: centre,
                  radius: radius,
                  empty: palette.outline,
                  text: palette.text,
                ),
                child: SizedBox.fromSize(
                  size: size,
                  child: counts == null
                      ? null
                      : Padding(
                          padding: EdgeInsets.fromLTRB(
                            middle.left,
                            middle.top,
                            size.width - middle.right,
                            size.height - middle.bottom,
                          ),
                          child: FittedBox(
                            fit: BoxFit.scaleDown,
                            child: Column(
                              children: [
                                Text(
                                  counts.$1,
                                  style: TextStyle(
                                    fontSize: width < 500 ? 24 : 40,
                                    fontWeight: FontWeight.w700,
                                    color: palette.text,
                                  ),
                                ),
                                Text(
                                  counts.$2,
                                  style: TextStyle(color: palette.mutedText),
                                ),
                              ],
                            ),
                          ),
                        ),
                ),
              ),
            ),
          ),
        ),
      );
    },
  );
}

class _SeatsPainter extends CustomPainter {
  const _SeatsPainter({
    required this.seats,
    required this.plan,
    required this.byGroup,
    required this.marked,
    required this.centre,
    required this.radius,
    required this.empty,
    required this.text,
  });

  final List<Seat> seats;
  final SeatPlan plan;
  final bool byGroup;
  final int? marked;
  final Offset centre;
  final double radius;

  /// The outline of a seat without a vote.
  final Color empty;
  final Color text;

  @override
  void paint(Canvas canvas, Size size) {
    final line = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1;
    final seatRadius = plan.radius * radius;
    for (final (index, seat) in seats.indexed) {
      final place = centre + plan.places[index] * radius;
      final colour = seatColour(seat, byGroup: byGroup);
      if (colour != null) {
        canvas.drawCircle(place, seatRadius, Paint()..color = colour);
      }
      // A pale colour would be lost on a pale page.
      if (colour == null || byGroup) {
        canvas.drawCircle(place, seatRadius - 0.5, line..color = empty);
      }
    }
    if (marked case final index?) {
      canvas.drawCircle(
        centre + plan.places[index] * radius,
        seatRadius + 2,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 3
          ..color = text,
      );
    }
  }

  @override
  bool shouldRepaint(_SeatsPainter old) =>
      old.seats != seats ||
      old.byGroup != byGroup ||
      old.marked != marked ||
      old.radius != radius ||
      old.empty != empty ||
      old.text != text;
}

/// Null for a seat without a vote, that is only outlined.
Color? seatColour(Seat seat, {required bool byGroup}) =>
    !voteColours.containsKey(seat.position)
    ? null
    : byGroup
    ? seat.group?.color ?? _noColour
    : voteColours[seat.position];

/// Of a group whose source gives none: its members must not look like empty seats.
const _noColour = Color(0xFF8A979E);

String _voteOf(Seat seat) => seat.position.isEmpty
    ? 'Aucun vote enregistré'
    : positionLabel(seat.position);

/// Who sits on the seat that is shown, or how to find out.
class _Who extends StatelessWidget {
  const _Who({required this.hemicycle, required this.api, required this.seat});

  final HemicycleController hemicycle;
  final PoliticsApi api;
  final Seat? seat;

  @override
  Widget build(BuildContext context) {
    final followed = hemicycle.followed;
    final (title, detail) = switch (seat) {
      final seat? => (
        seat.vote?.name ??
            (seat.group == null
                ? 'Une personne sans nom publié'
                : 'Un membre du groupe'),
        [?seat.group?.name, _voteOf(seat)].join(' · '),
      ),
      null when followed != null => (
        followed.name,
        'N’est pas dans la liste de ce scrutin.',
      ),
      null => (
        'Touchez un siège',
        'pour voir qui y siège, et suivre cette personne d’un scrutin à '
            'l’autre.',
      ),
    };
    return Surface(
      variant: Variant.tonal,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(title, style: bold),
          Text(detail),
          if (followed != null)
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                ActionButton(
                  label: 'Votes et intérêts de ${followed.name}',
                  variant: Variant.outlined,
                  size: ControlSize.small,
                  onPressed: () => showModal<void>(
                    context,
                    title: followed.name,
                    maxWidth: 720,
                    builder: (_) => PersonPolitics(
                      api: api,
                      person: followed,
                      day: hemicycle.day,
                    ),
                  ),
                ),
                ActionButton(
                  label: 'Ne plus suivre',
                  variant: Variant.plain,
                  tone: Tone.neutral,
                  size: ControlSize.small,
                  onPressed: () => hemicycle.followPerson(null),
                ),
              ],
            ),
        ],
      ),
    );
  }
}

class _Legend extends StatelessWidget {
  const _Legend({
    required this.ballot,
    required this.seats,
    required this.byGroup,
  });

  final Ballot ballot;
  final List<Seat> seats;
  final bool byGroup;

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    int count(bool Function(Seat seat) test) => seats.where(test).length;
    final lines = byGroup
        ? [
            for (final group in groupsInOrder(ballot))
              (
                group.color ?? _noColour,
                group.name,
                count((seat) => seat.group?.code == group.code),
              ),
          ]
        : [
            for (final MapEntry(key: position, value: colour)
                in voteColours.entries)
              (
                colour,
                positionLabel(position),
                count((seat) => seat.position == position),
              ),
          ];
    final without = count((seat) => !voteColours.containsKey(seat.position));
    return Wrap(
      spacing: 16,
      runSpacing: 6,
      children: [
        for (final (colour, label, count) in [
          for (final line in lines)
            if (line.$3 > 0) line,
          if (without > 0) (null, 'Pas de voix', without),
        ])
          Row(
            mainAxisSize: MainAxisSize.min,
            spacing: 6,
            children: [
              Container(
                width: 12,
                height: 12,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: colour,
                  border: Border.all(color: palette.outline),
                ),
              ),
              Flexible(child: Text('$label ($count)')),
            ],
          ),
      ],
    );
  }
}
