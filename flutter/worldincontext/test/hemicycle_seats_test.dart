import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:worldincontext/src/politics/hemicycle_seats.dart';
import 'package:worldincontext/src/politics/hemicycle_view.dart';
import 'package:worldincontext/src/politics/politics_api.dart';

typedef Json = Map<String, Object?>;

Json fixture() =>
    jsonDecode(File('test/fixtures/ballots.json').readAsStringSync()) as Json;

List<(String?, String, String?)> seated(Json ballot) => [
  for (final seat in seatsOf(Ballot.fromJson(ballot)))
    (seat.group?.code, seat.position, seat.vote?.name),
];

void main() {
  Json group(Json ballot, int index) =>
      (ballot['groups']! as List<Object?>)[index]! as Json;

  test('the groups sit from left to right', () {
    expect(seated(fixture()), [
      ('blue', 'against', 'Cleo'),
      ('red', 'for', 'Ada'),
      ('red', 'abstention', 'Ben'),
    ]);
  });

  test('without their places, the largest is first', () {
    final ballot = fixture();
    group(ballot, 0)['place'] = null;
    group(ballot, 1)['place'] = null;
    expect(seated(ballot).first.$1, 'red');
    // Those who do not sit together come after the others.
    group(ballot, 1)['place'] = 9;
    expect(seated(ballot).first.$1, 'blue');
  });

  test('a member without a vote keeps an empty seat', () {
    final ballot = fixture();
    group(ballot, 1)['members'] = 2;
    expect(seated(ballot)[1], ('blue', '', null));
  });

  test('a vote never looks like an empty seat, even without a colour', () {
    final ballot = fixture();
    group(ballot, 1)['members'] = 2;
    final [voter, empty, ...] = seatsOf(Ballot.fromJson(ballot));
    expect(voter.group!.color, isNull);
    for (final byGroup in [true, false]) {
      expect(seatColour(voter, byGroup: byGroup), isNotNull);
      expect(seatColour(empty, byGroup: byGroup), isNull);
    }
  });

  test('votes that are counted but not named have a seat', () {
    final ballot = fixture();
    ballot['votes'] = <Object?>[];
    expect(seated(ballot), [
      ('blue', 'against', null),
      ('red', 'for', null),
      ('red', 'abstention', null),
    ]);
    ballot['groups'] = <Object?>[];
    expect(seated(ballot).map((seat) => seat.$2), [
      'for',
      'abstention',
      'against',
    ]);
    for (final count in ['votes_for', 'votes_against', 'abstentions']) {
      ballot[count] = null;
    }
    expect(seated(ballot), isEmpty);
  });

  for (final layout in RoomLayout.values) {
    test('the seats of a ${layout.name} room do not touch', () {
      for (final count in [0, 1, 2, 3, 13, 60, 348, 577, 925]) {
        final SeatPlan(:places, :radius, :bounds, :middle) = SeatPlan(
          count,
          layout,
        );
        expect(places, hasLength(count));
        for (final (index, place) in places.indexed) {
          expect(bounds.inflate(0.001).contains(place), isTrue);
          expect(middle.contains(place), isFalse);
          for (final other in places.skip(index + 1)) {
            expect(
              (place - other).distance,
              greaterThan(radius * 2),
              reason: '$count seats',
            );
          }
        }
      }
    });
  }

  test('neighbours in the list sit on the same side of the room', () {
    final benches = SeatPlan(650, RoomLayout.benches).places;
    expect(benches.take(300).every((seat) => seat.dy < 0), isTrue);
    expect(benches.skip(350).every((seat) => seat.dy > 0), isTrue);
    for (final layout in RoomLayout.values) {
      expect(SeatPlan(650, layout).places.first.dx, lessThan(0.01));
    }
  });

  test('an unknown layout has no name', () {
    expect(RoomLayout.read('benches'), RoomLayout.benches);
    expect(RoomLayout.read(''), isNull);
    expect(RoomLayout.read('star'), isNull);
  });
}
