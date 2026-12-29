import 'api.dart';

/// The figures of every country, year after year, and the rank that they give.
class Race {
  Race.fromJson(Json json)
    : this._(
        first: json['from'] as int? ?? 0,
        last: json['to'] as int? ?? -1,
        runners: [
          for (final country in json['countries']! as List<Object?>)
            Runner._(country! as Json, json['from']! as int),
        ],
        sources: [
          for (final source in json['sources']! as List<Object?>)
            Source.fromJson(source! as Json),
        ],
      );

  Race._({
    required this.first,
    required this.last,
    required this.runners,
    required this.sources,
  }) {
    for (var year = first; year <= last; year++) {
      final order = _order(year);
      _orders.add(order);
      for (final (index, runner) in order.indexed) {
        final before = index == 0 ? null : order[index - 1];
        // Two equal figures share a rank.
        runner._ranks[year] =
            before != null && before.valueIn(year) == runner.valueIn(year)
            ? before._ranks[year]!
            : index + 1;
      }
    }
  }

  /// Both included. There is no year at all when [isEmpty].
  final int first, last;
  final List<Runner> runners;
  final List<Source> sources;

  final _orders = <List<Runner>>[];

  bool get isEmpty => last < first;

  /// Those with a figure that year, the highest first.
  List<Runner> orderIn(int year) => _orders[year - first];

  Runner? runner(String? id) =>
      runners.where((runner) => runner.id == id).firstOrNull;

  /// Everyone who is among the first [places] in some year.
  Set<Runner> contenders(int places) => {
    for (final order in _orders) ...order.take(places),
  };

  List<Runner> _order(int year) =>
      runners.where((runner) => runner.valueIn(year) != null).toList()
        ..sort((a, b) {
          final order = b.valueIn(year)!.compareTo(a.valueIn(year)!);
          return order != 0 ? order : a.id.compareTo(b.id);
        });
}

/// A country in a [Race].
class Runner {
  Runner._(Json json, this._first)
    : id = json['territory_id']! as String,
      names = Names.fromJson(json),
      _values = [
        for (final value in json['values']! as List<Object?>)
          if (value case final String value) num.parse(value) else null,
      ],
      projected = (json['projected']! as List<Object?>).cast<int>().toSet();

  final String id;
  final Names names;
  final int _first;

  final List<num?> _values;

  /// The years whose figure is a projection.
  final Set<int> projected;

  final _ranks = <int, int>{};

  /// Null without a figure: it does not run that year.
  num? valueIn(int year) => _values[year - _first];

  /// By year, for the years with a figure only, from the first one.
  Map<int, int> get ranks => _ranks;
}
