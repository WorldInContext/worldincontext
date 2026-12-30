import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'events_controller.dart';
import 'format.dart';
import 'icons.dart';
import 'loaded.dart';
import 'parts.dart';

/// The events of the day, or those of the place chosen on the map.
class EventsPanel extends StatelessWidget {
  const EventsPanel({super.key, required this.events});

  final EventsController events;

  @override
  Widget build(BuildContext context) => Panel(
    title: 'Événements au ${formatDay(events.day)}',
    scrollable: true,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (events.place == null) _Zones(events: events),
        if (events.events.error case final error?)
          Failure(error: error, onRetry: events.retry)
        else if (events.events.value case final found?)
          ..._found(found)
        else
          const Waiting(),
      ],
    ),
  );

  List<Widget> _found(Events found) {
    final place = events.place;
    final shown = [
      for (final event in found.events)
        // Dozens of them on any day: the world only lists them in short.
        if (place == null
            ? !event.isNatural
            : event.places.any((one) => one.id == place.id))
          event,
    ];
    return [
      if (place != null)
        Align(
          alignment: Alignment.centerLeft,
          child: ActionButton(
            label: '${place.name} : revenir au monde',
            icon: Icons.public,
            size: ControlSize.small,
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: () => events.lookIn(null),
          ),
        ),
      if (shown.isEmpty && (place != null || found.events.isEmpty))
        const Empty('Aucun événement connu à cette date.')
      else if (shown.isNotEmpty)
        Text(
          formatCount(shown.length, 'événement connu', 'événements connus'),
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
      const Notice(
        icon: Icons.info_outline,
        message: 'Une zone vide ne veut pas dire qu’il ne s’y passait rien.',
      ),
      if (place == null) ...[
        _Natural(
          title: 'Volcans actifs',
          events: found.events.where(
            (event) => event.isNatural && !event.isEarthquake,
          ),
          onOpen: events.lookIn,
        ),
        _Natural(
          title: 'Séismes depuis un an',
          events: found.events.where((event) => event.isEarthquake),
          onOpen: events.lookIn,
        ),
      ],
      // The latest news first, then what was going on.
      for (final event in shown.reversed)
        if (event.isNews) _EventCard(event),
      for (final event in shown)
        if (!event.isNews) _EventCard(event),
      for (final source in place == null ? found.sources : found.used)
        _SourceCard(source),
    ];
  }
}

/// The earthquakes or the volcanoes of the day, the latest first. Their marks are on the map.
class _Natural extends StatelessWidget {
  const _Natural({
    required this.title,
    required this.events,
    required this.onOpen,
  });

  /// Events listed. All of them are on the map.
  static const _most = 8;

  final String title;

  /// The oldest first.
  final Iterable<WorldEvent> events;

  /// Shows what happened at a place.
  final ValueChanged<EventPlace> onOpen;

  @override
  Widget build(BuildContext context) {
    final latest = events.toList().reversed;
    if (latest.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          '$title : ${latest.length}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        for (final event in latest.take(_most))
          ListRow(
            label: event.title,
            detail: _summary(event),
            trailing: event.places.isEmpty
                ? null
                : const Icon(Icons.chevron_right),
            onTap: event.places.isEmpty
                ? null
                : () => onOpen(event.places.first),
          ),
        if (latest.length > _most)
          Text(
            'Et ${formatCount(latest.length - _most, 'autre', 'autres')} sur la carte.',
          ),
      ],
    );
  }
}

/// `Séisme, 11 mars 2011 · 18 423 morts`. Unknown deaths are left out where most have none.
String _summary(WorldEvent event) => [
  '${event.category}, ${formatEventPeriod(event.period)}',
  if (event.tellsDeaths) formatDeaths(event),
].join(' · ');

/// The wars whose fights are drawn on the map.
class _Zones extends StatelessWidget {
  const _Zones({required this.events});

  /// Wars listed. All of them are on the map.
  static const _most = 8;

  /// A day has the battles of one source or the deaths of another, rarely both.
  static int _weight(ConflictZone zone) => zone.deaths ?? zone.fights;

  final EventsController events;

  @override
  Widget build(BuildContext context) {
    if (events.zones.error != null) {
      return Notice(
        icon: Icons.error_outline,
        tone: Tone.danger,
        title: 'Zones de conflit non chargées',
        message: 'Les zones de conflit de cette date n’ont pas pu être lues.',
        action: ActionButton(
          label: 'Réessayer les zones',
          variant: Variant.outlined,
          tone: Tone.danger,
          size: ControlSize.small,
          onPressed: events.retry,
        ),
      );
    }
    // The largest wars first: many others only have one fight.
    final zones = [...?events.zones.value?.zones]
      ..sort((a, b) => _weight(b).compareTo(_weight(a)));
    if (zones.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          formatCount(zones.length, 'zone de conflit', 'zones de conflit'),
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        for (final zone in zones.take(_most))
          ListRow(label: zone.title, detail: formatFights(zone)),
        if (zones.length > _most)
          Text(
            'Et ${formatCount(zones.length - _most, 'autre zone', 'autres zones')}, moins importantes.',
          ),
        Text(
          'Une zone couvre les alentours des combats connus dans les six mois avant ou après : '
          '150 km autour d’une bataille, ou 75 km depuis 1989, où chaque mois est connu. '
          'Ce n’est pas une ligne de front. '
          'Source : ${[for (final source in events.zones.value!.used) '${source.publisher} (${source.license})'].join(' ; ')}',
          style: TextStyle(
            fontSize: 12,
            color: ThemeTokens.of(context).palette.mutedText,
          ),
        ),
      ],
    );
  }
}

class _EventCard extends StatelessWidget {
  const _EventCard(this.event);

  final WorldEvent event;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    Widget detail(String text) =>
        Text(text, style: TextStyle(fontSize: 12, color: muted));
    final places = [
      for (final place in event.places)
        // A battle has its own point, with its own name.
        if (place.name.isNotEmpty &&
            foldText(place.name) != foldText(event.title))
          place.name,
    ];
    final located = event.places.any((place) => place.point != null);
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(
            event.title,
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
          ),
          Row(
            spacing: 6,
            children: [
              if (AppIcons.ofEvent(event.kind) case final icon?)
                Icon(icon, size: 18, color: muted),
              Expanded(
                child: Text(
                  '${event.category}, ${formatEventPeriod(event.period)}',
                ),
              ),
            ],
          ),
          if (event.tellsDeaths)
            Text(
              toBeginningOfSentenceCase(formatDeaths(event)),
              style: event.deaths == null
                  ? null
                  : const TextStyle(fontWeight: FontWeight.w700),
            ),
          if (places.isNotEmpty)
            Text(
              '${places.length > 1 ? 'Lieux' : 'Lieu'} : ${places.join(', ')}',
            )
          else if (!located && event.kind != 'conflict')
            const Text('Sans lieu précis : pas de repère sur la carte.'),
          if (event.hasUnknownDays)
            const Tag('Jours exacts inconnus', tone: Tone.warning),
          if (event.location.isNotEmpty)
            detail('Lieu dans les mots de la source : ${event.location}'),
          if (event.note.isNotEmpty)
            detail('Remarque de la source : ${event.note}'),
          if (event.citation.isNotEmpty) detail('D’après : ${event.citation}'),
        ],
      ),
    );
  }
}

class _SourceCard extends StatelessWidget {
  const _SourceCard(this.source);

  final EventSource source;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    Widget detail(String text) =>
        Text(text, style: TextStyle(fontSize: 12, color: muted));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 6,
      children: [
        const Divider(),
        Text(
          'Source : ${source.publisher}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        detail(source.name),
        if (source.note.isNotEmpty) Text(source.note),
        detail(
          source.license.isEmpty
              ? 'Licence non renseignée'
              : 'Licence : ${source.license}',
        ),
        SourceLink(source.url),
      ],
    );
  }
}

/// What is known to have happened in the territory that is open, at any time. Nothing at all
/// when no source knows.
class EventsSection extends StatelessWidget {
  const EventsSection({
    super.key,
    required this.history,
    required this.day,
    required this.onOpen,
    required this.onRetry,
  });

  final Loaded<Events> history;
  final DateTime day;

  /// Shows the events of the day of one of them, on the map.
  final ValueChanged<WorldEvent> onOpen;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    if (history.error != null) {
      return Notice(
        icon: Icons.error_outline,
        tone: Tone.danger,
        title: 'Événements non chargés',
        message: 'Les événements de ce territoire n’ont pas pu être lus.',
        action: ActionButton(
          label: 'Réessayer',
          variant: Variant.outlined,
          tone: Tone.danger,
          size: ControlSize.small,
          onPressed: onRetry,
        ),
      );
    }
    final found = history.value;
    if (found == null || found.events.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        // Apart: a country with volcanoes has more eruptions than battles, and news every week.
        for (final (title, isShown) in <(String, bool Function(WorldEvent))>[
          (
            'Événements de son histoire',
            (event) => !event.isNatural && !event.isNews,
          ),
          ('Actualité', (event) => event.isNews),
          ('Séismes et éruptions', (event) => event.isNatural),
        ])
          _History(
            title: title,
            events: [
              for (final event in found.events)
                if (isShown(event)) event,
            ],
            day: day,
            onOpen: onOpen,
          ),
        Text(
          'Les morts sont ceux de tout l’événement, souvent plus large que ce territoire. '
          'Source : ${[for (final source in found.used) '${source.publisher} (${source.license})'].join(' ; ')}',
          style: TextStyle(
            fontSize: 12,
            color: ThemeTokens.of(context).palette.mutedText,
          ),
        ),
      ],
    );
  }
}

class _History extends StatefulWidget {
  const _History({
    required this.title,
    required this.events,
    required this.day,
    required this.onOpen,
  });

  final String title;
  final List<WorldEvent> events;
  final DateTime day;
  final ValueChanged<WorldEvent> onOpen;

  @override
  State<_History> createState() => _HistoryState();
}

class _HistoryState extends State<_History> {
  /// Events shown before the button.
  static const _few = 5;

  /// Events shown after it: a country can have thousands of battles.
  static const _many = 100;

  bool _all = false;

  @override
  Widget build(BuildContext context) {
    final events = widget.events;
    if (events.isEmpty) return const SizedBox.shrink();
    int distance(WorldEvent event) => (event.period.from.earliest ?? widget.day)
        .difference(widget.day)
        .inDays
        .abs();
    // The closest ones to the day, and still the oldest first.
    final closest =
        ([...events]..sort((a, b) => distance(a).compareTo(distance(b))))
            .take(_all ? _many : _few)
            .toSet();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(widget.title, style: const TextStyle(fontWeight: FontWeight.w700)),
        for (final event in events)
          if (closest.contains(event))
            ListRow(
              label: event.title,
              detail: _summary(event),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => widget.onOpen(event),
            ),
        if (events.length > _few)
          Align(
            alignment: Alignment.centerLeft,
            child: ActionButton(
              label: switch (events.length) {
                _ when _all => 'Réduire',
                > _many => 'Afficher les $_many plus proches',
                final count => 'Afficher les $count',
              },
              variant: Variant.plain,
              size: ControlSize.small,
              onPressed: () => setState(() => _all = !_all),
            ),
          ),
      ],
    );
  }
}
