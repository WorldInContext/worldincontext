import 'dart:math';
import 'dart:ui';

import 'politics_api.dart';

/// Someone in the chamber, or a member of a group of whom nothing more is known.
class Seat {
  const Seat({required this.position, this.group, this.vote});

  /// `for`, `against`, `abstention`, `not_voting`, or empty when no vote is recorded.
  final String position;

  /// Null for those who belong to none, or when the source does not say.
  final GroupResult? group;

  /// Null when the source does not name who sits there.
  final Vote? vote;
}

const _positions = ['for', 'abstention', 'against', 'not_voting', ''];

/// The groups as they sit, from left to right. The largest first when the source does not say.
List<GroupResult> groupsInOrder(Ballot ballot) {
  int size(GroupResult group) => group.members ?? 0;
  return [...ballot.groups]..sort(
    (a, b) => switch ((a.place, b.place)) {
      (final one?, final other?) => one.compareTo(other),
      // Those who do not sit together come last.
      (null, final _?) => 1,
      (final _?, null) => -1,
      _ => size(b).compareTo(size(a)),
    },
  );
}

/// One seat for each member of each group, in the order of [groupsInOrder]. In a group, those
/// who voted alike are together.
///
/// A member who is not in the list of votes has an empty position: the source does not say why.
List<Seat> seatsOf(Ballot ballot) {
  final seats = <Seat>[];
  void add(GroupResult? group, Tally tally, int? members, List<Vote> votes) {
    var count = 0;
    for (final position in _positions) {
      final named = [
        for (final vote in votes)
          if (vote.position == position) vote,
      ];
      final counted = switch (position) {
        'for' => tally.votesFor,
        'abstention' => tally.abstentions,
        'against' => tally.against,
        // What is left of the group.
        '' => (members ?? 0) - count,
        _ => null,
      };
      // Some sources count the votes and only name a few people.
      final total = max(named.length, counted ?? 0);
      for (var i = 0; i < total; i++) {
        seats.add(
          Seat(
            position: position,
            group: group,
            vote: i < named.length ? named[i] : null,
          ),
        );
      }
      count += total;
    }
  }

  final byGroup = <String?, List<Vote>>{};
  for (final vote in ballot.votes) {
    (byGroup[vote.group] ??= []).add(vote);
  }
  for (final group in groupsInOrder(ballot)) {
    add(
      group,
      group.tally,
      group.members,
      byGroup.remove(group.code) ?? const [],
    );
  }
  final others = [for (final votes in byGroup.values) ...votes];
  if (ballot.groups.isEmpty) {
    add(null, ballot.summary.tally, null, others);
  } else {
    for (final position in _positions) {
      for (final vote in others) {
        if (vote.position == position) {
          seats.add(Seat(position: position, vote: vote));
        }
      }
    }
  }
  return seats;
}

/// How the seats of a chamber are set out. The names are those of the API.
enum RoomLayout {
  semicircle,

  /// Two sides that face each other.
  benches,
  horseshoe,
  circle,

  /// Rows that face the chair.
  rows;

  /// Null for a layout that is not known.
  static RoomLayout? read(String name) => values.asNameMap()[name];
}

/// The rows of seats of a room. All are seen from above, with the chair at the bottom.
///
/// The place of a row goes from [first] to [last], and a seat is at a share of the length of its
/// row, from 0 to 1, starting from the left of the chair.
class _Room {
  const _Room({
    required this.first,
    required this.last,
    required this.length,
    required this.at,
    required this.bounds,
    required this.middle,
    this.closed = false,
  });

  factory _Room.of(RoomLayout layout) => switch (layout) {
    .semicircle => _Room(
      first: _inner,
      last: 1,
      length: (row) => pi * row,
      at: (row, share) => _turn(row, pi * share),
      bounds: const Rect.fromLTRB(-1, -1, 1, 0),
      middle: const Rect.fromLTRB(-0.3, -0.28, 0.3, 0),
    ),
    .circle => _Room(
      first: _inner,
      last: 1,
      length: (row) => 2 * pi * row,
      at: (row, share) => _turn(row, 2 * pi * share - pi / 2),
      bounds: const Rect.fromLTRB(-1, -1, 1, 1),
      middle: const Rect.fromLTRB(-0.3, -0.2, 0.3, 0.2),
      closed: true,
    ),
    .horseshoe => _Room(
      first: _inner,
      last: 1,
      length: (row) => pi * row + 2 * _arm,
      at: (row, share) {
        final along = share * (pi * row + 2 * _arm);
        if (along < _arm) return Offset(-row, _arm - along);
        final after = along - _arm - pi * row;
        return after > 0
            ? Offset(row, after)
            : _turn(row, (along - _arm) / row);
      },
      bounds: const Rect.fromLTRB(-1, -1, 1, _arm),
      middle: const Rect.fromLTRB(-0.3, 0, 0.3, 0.4),
    ),
    .benches => _Room(
      first: 0.25,
      last: 0.7,
      length: (_) => 4,
      // Along one side, then back along the other.
      at: (row, share) => share <= 0.5
          ? Offset(4 * share - 1, -row)
          : Offset(3 - 4 * share, row),
      bounds: const Rect.fromLTRB(-1, -0.7, 1, 0.7),
      middle: const Rect.fromLTRB(-0.5, -0.17, 0.5, 0.17),
    ),
    .rows => _Room(
      first: 0,
      last: 0.8,
      length: (_) => 2,
      at: (row, share) => Offset(2 * share - 1, -row),
      bounds: const Rect.fromLTRB(-1, -0.8, 1, 0.42),
      middle: const Rect.fromLTRB(-0.5, 0.12, 0.5, 0.42),
    ),
  };

  static const _inner = 0.42;

  /// The length of each straight side of a horseshoe.
  static const _arm = 0.7;

  /// On a circle, from its left end and clockwise.
  static Offset _turn(double radius, double angle) =>
      Offset(-cos(angle), -sin(angle)) * radius;

  final double first, last;
  final double Function(double row) length;
  final Offset Function(double row, double share) at;
  final Rect bounds, middle;

  /// The end of a row meets its start.
  final bool closed;

  /// The place of each of [count] rows.
  List<double> rows(int count) => [
    for (var row = 0; row < count; row++)
      count == 1 ? last : first + (last - first) * row / (count - 1),
  ];

  /// How many seats fit in [count] rows when they are as far apart as the rows.
  int capacity(int count) {
    if (count == 1) return 12;
    final gap = (last - first) / (count - 1);
    return [for (final row in rows(count)) (length(row) / gap).floor() + 1]
        .reduce((a, b) => a + b);
  }

  /// The share of the row at which seat [index] of [size] is.
  double share(int index, int size) => size == 1
      ? 0.5
      : closed
      ? (index + 0.5) / size
      : index / (size - 1);
}

/// Where the seats of a room are, from the left of the chair to its right.
class SeatPlan {
  factory SeatPlan(int count, [RoomLayout layout = RoomLayout.semicircle]) {
    final room = _Room.of(layout);
    if (count == 0) return SeatPlan._([], 0, room.bounds, room.middle);
    // About as far from each other along a row as from a row to the next.
    var rows = 1;
    while (rows < 20 && room.capacity(rows) < count) {
      rows++;
    }
    final lines = room.rows(rows);
    final whole = lines.map(room.length).reduce((a, b) => a + b);
    final sizes = [
      for (final line in lines) (count * room.length(line) / whole).floor(),
    ];
    var left = count - sizes.reduce((a, b) => a + b);
    for (var row = rows - 1; left > 0; row = (row - 1 + rows) % rows) {
      sizes[row]++;
      left--;
    }
    final places = <({double share, int row, Offset at})>[
      for (final (row, size) in sizes.indexed)
        for (var i = 0; i < size; i++)
          if (room.share(i, size) case final share)
            (share: share, row: row, at: room.at(lines[row], share)),
    ];
    places.sort((a, b) {
      final order = a.share.compareTo(b.share);
      return order == 0 ? a.row.compareTo(b.row) : order;
    });
    final gap = rows == 1
        ? whole / max(count, 6)
        : min((room.last - room.first) / (rows - 1), whole / count);
    return SeatPlan._(
      [for (final place in places) place.at],
      // A few seats must not cover the middle.
      min(gap * 0.4, 0.08),
      room.bounds,
      room.middle,
    );
  }

  const SeatPlan._(this.places, this.radius, this.bounds, this.middle);

  /// The centre of each seat, in a room that goes from -1 to 1.
  final List<Offset> places;

  /// The one of each seat.
  final double radius;

  /// What holds the centres of the seats.
  final Rect bounds;

  /// A part of the room without seats.
  final Rect middle;
}
