import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'format.dart';
import 'json.dart';
import 'parts.dart';
import 'languages.dart';

/// How fresh what comes from a source is.
class Freshness {
  Freshness.fromJson(Json json)
    : code = json['code']! as String,
      _name = json['name']! as String,
      readAt = DateTime.parse(json['read_at']! as String).toLocal(),
      copiedOn = readDay(json['copied_on']),
      isLate = json['is_late']! as bool,
      citations = readStrings(json['citations']),
      topics = readList(
        json['topics'],
        (topic) => (
          code: topic['code']! as String,
          name: topic['name']! as String,
          lastDay: readDay(topic['last_day']),
        ),
      );

  final String code;
  final String _name;
  String get name => named(_name);

  /// The last time that it was read with success.
  final DateTime readAt;

  /// The day of the copy that was read, if the source could not be reached.
  final DateTime? copiedOn;

  /// Whether it should already have been read again.
  final bool isLate;

  /// The texts that credit it, where its code is not given.
  final List<String> citations;

  /// What it is about. The last day is null if the data has no end, or no date.
  final List<({String code, String name, DateTime? lastDay})> topics;
}

/// Gives every [FreshnessNote] below, even in a window, what is known of the sources.
class FreshnessScope extends InheritedWidget {
  const FreshnessScope({
    super.key,
    required this.sources,
    required this.today,
    required super.child,
  });

  /// By code. Empty until it is known.
  final Map<String, Freshness> sources;

  final DateTime today;

  @override
  bool updateShouldNotify(FreshnessScope old) =>
      sources != old.sources || today != old.today;
}

/// More days than this in one sentence would not be read.
const _mostDays = 3;

/// `Data up to 19 December 2026`, or the day of each topic when they differ.
///
/// Null if there is no day to give: the data has no end, or goes further than [today].
String? formatLastKnown(
  Freshness freshness, {
  required DateTime today,
  String? topic,
}) {
  final about = freshness.topics.where((one) => one.code == topic).toList();
  final known = [
    for (final one in about.isEmpty ? freshness.topics : about)
      if (one.lastDay case final day?) (name: named(one.name), day: day),
  ]..sort((a, b) => b.day.compareTo(a.day));
  if (known.isEmpty || known.first.day.isAfter(today)) return null;
  final days = {for (final one in known) one.day};
  if (days.length == 1 || known.length > _mostDays) {
    return texts.dataUntil(_until(known.first.day));
  }
  return [for (final (:name, :day) in known) '$name ${_until(day)}']
      .join(' · ');
}

String _until(DateTime day) => day.month == 12 && day.day == 31
    ? texts.untilEndOf(day.year)
    : texts.untilDay(formatDay(day));

/// Until when the data of a source goes, and whether it comes from a copy. To put beside all that
/// comes from it. Nothing if no import reads it.
class FreshnessNote extends StatelessWidget {
  const FreshnessNote(
    this.source, {
    super.key,
    this.topic,
    this.isNamed = false,
  });

  /// The code of the source.
  final String source;

  /// The code of what is shown, to only give its last day.
  final String? topic;

  /// Whether to say which source it is: nothing else does, beside several ones.
  final bool isNamed;

  @override
  Widget build(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<FreshnessScope>();
    final freshness = scope?.sources[source];
    if (scope == null || freshness == null) return const SizedBox.shrink();
    final Freshness(:copiedOn, :readAt, :isLate) = freshness;
    final text = [
      ?formatLastKnown(freshness, today: scope.today, topic: topic),
      copiedOn == null
          ? texts.sourceReadOn(formatDay(readAt))
          : texts.sourceWasSilent,
    ].join(' · ');
    return Wrap(
      spacing: 8,
      runSpacing: 4,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (copiedOn != null)
          Tag(
            texts.copyOf(formatDay(copiedOn)),
            icon: Icons.file_copy_outlined,
            tone: Tone.warning,
          ),
        if (isLate) Tag(texts.late, icon: Icons.schedule, tone: Tone.warning),
        Muted(isNamed ? texts.labelled(freshness.name, text) : text),
      ],
    );
  }
}

/// The [FreshnessNote] of what is only known by the text that credits its source, such as borders
/// and points. Several sources can have the same text: each one is then named.
class CitationFreshness extends StatelessWidget {
  const CitationFreshness(this.citation, {super.key});

  final String citation;

  @override
  Widget build(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<FreshnessScope>();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 4,
      children: freshnessNotes([
        for (final source in scope?.sources.values ?? const <Freshness>[])
          if (source.citations.contains(citation)) source.code,
      ]),
    );
  }
}

/// The notes of the sources of a list, each one once.
List<Widget> freshnessNotes(Iterable<String> sources, {String? topic}) {
  final codes = sources.toSet();
  return [
    for (final code in codes)
      FreshnessNote(code, topic: topic, isNamed: codes.length > 1),
  ];
}
