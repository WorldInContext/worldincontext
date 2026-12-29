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

/// Where the seats of a half circle are, from its left to its right.
class SeatPlan {
  factory SeatPlan(int count) {
    if (count == 0) return const SeatPlan._([], 0);
    // About as far from each other along a row as from a row to the next.
    var rows = 1;
    while (rows < 20 && _capacity(rows) < count) {
      rows++;
    }
    final radii = [
      for (var row = 0; row < rows; row++)
        rows == 1 ? 1.0 : _inner + (1 - _inner) * row / (rows - 1),
    ];
    final whole = radii.reduce((a, b) => a + b);
    final sizes = [
      for (final radius in radii) (count * radius / whole).floor(),
    ];
    var left = count - sizes.reduce((a, b) => a + b);
    for (var row = rows - 1; left > 0; row = (row - 1 + rows) % rows) {
      sizes[row]++;
      left--;
    }
    final places = <({double angle, Offset at})>[
      for (final (row, size) in sizes.indexed)
        for (var i = 0; i < size; i++)
          if (pi * (1 - (size == 1 ? 0.5 : i / (size - 1))) case final angle)
            (angle: angle, at: Offset(cos(angle), -sin(angle)) * radii[row]),
    ];
    places.sort((a, b) {
      final order = b.angle.compareTo(a.angle);
      return order == 0 ? a.at.distance.compareTo(b.at.distance) : order;
    });
    final gap = rows == 1
        ? pi / max(count, 6)
        : min((1 - _inner) / (rows - 1), pi * whole / count);
    return SeatPlan._([for (final place in places) place.at], gap * 0.4);
  }

  const SeatPlan._(this.places, this.radius);

  static const _inner = 0.42;

  /// How many seats fit in [rows] when they are as far apart as the rows.
  static int _capacity(int rows) {
    if (rows == 1) return 12;
    final gap = (1 - _inner) / (rows - 1);
    var capacity = 0;
    for (var row = 0; row < rows; row++) {
      capacity += (pi * (_inner + gap * row) / gap).floor() + 1;
    }
    return capacity;
  }

  /// The centre of each seat. The one of the half circle is at the origin, and its radius is 1.
  final List<Offset> places;

  /// The one of each seat.
  final double radius;
}
