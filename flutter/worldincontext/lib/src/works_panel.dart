import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'config.dart';
import 'format.dart';
import 'parts.dart';
import 'works_controller.dart';

/// The works of the place that is open, or the search and the list of places.
class WorksPanel extends StatelessWidget {
  const WorksPanel({super.key, required this.works, required this.onDay});

  final WorksController works;

  /// Changes the day of the whole screen.
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => switch (works.open) {
    // The key starts each place at the top.
    final place? => _PlacePanel(
      key: ValueKey(place.id),
      works: works,
      place: place,
    ),
    null => _PlacesPanel(works: works, onDay: onDay),
  };
}

class _PlacesPanel extends StatefulWidget {
  const _PlacesPanel({required this.works, required this.onDay});

  final WorksController works;
  final ValueChanged<DateTime> onDay;

  @override
  State<_PlacesPanel> createState() => _PlacesPanelState();
}

class _PlacesPanelState extends State<_PlacesPanel> {
  /// There can be 15,000 places: beyond this, the user looks for one by its name.
  static const _rows = 100;

  late String _search = widget.works.search;
  String _name = '';

  void _find(String search) {
    setState(() => _search = search);
    widget.works.searchFor(search.trim());
  }

  @override
  Widget build(BuildContext context) {
    final works = widget.works;
    return Panel(
      title: 'Travaux publics au ${formatDay(works.day)}',
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          InputField(
            label: 'Chercher dans les titres',
            hint: 'rond-point, giratoire',
            help: 'Une virgule sépare deux mots au choix.',
            value: _search,
            onChanged: (text) => setState(() => _search = text ?? ''),
            onSubmitted: _find,
            suffix: ActionButton(
              label: 'Chercher',
              icon: Icons.search,
              iconOnly: true,
              variant: Variant.plain,
              onPressed: () => _find(_search),
            ),
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final (:label, :search) in [
                (label: 'Tous', search: ''),
                ...workSearches,
              ])
                Semantics(
                  selected: search == works.search,
                  child: ActionButton(
                    label: label,
                    size: ControlSize.small,
                    variant: search == works.search
                        ? Variant.filled
                        : Variant.outlined,
                    tone: search == works.search ? Tone.primary : Tone.neutral,
                    onPressed: () => _find(search),
                  ),
                ),
            ],
          ),
          if (works.places.error case final error?)
            Failure(error: error, onRetry: works.retry)
          else if (works.places.value case final found?)
            ..._found(found)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _found(WorkPlaces found) {
    if (found.sources.isEmpty) {
      return const [Empty('Aucun travail n’est publié.')];
    }
    final name = foldText(_name.trim());
    final places = [
      for (final place in found.places)
        if (foldText(formatPlace(place)).contains(name)) place,
    ];
    if (found.places.length > _rows) {
      places.sort((a, b) => b.works.compareTo(a.works));
    } else {
      places.sort(
        (a, b) => foldText(formatPlace(a)).compareTo(foldText(formatPlace(b))),
      );
    }
    return [
      if (found.count == 0)
        const Empty('Aucun travail trouvé à cette date.')
      else ...[
        Text(
          '${formatCount(found.count, 'projet', 'projets')} dans '
          '${formatCount(found.places.length, 'lieu', 'lieux')}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        if (found.withoutPlace > 0)
          Text(
            '${formatCount(found.withoutPlace, 'projet n’a', 'projets n’ont')} '
            'pas de lieu dans la source.',
          ),
      ],
      // The days of each source are said only when they explain a hole.
      if (found.count == 0)
        for (final source in found.sources)
          if (_nearest(source) case final day?)
            Notice(
              icon: Icons.event_busy,
              message:
                  '${source.publisher} : données '
                  '${source.firstDay == null ? '' : 'du ${formatDay(source.firstDay!)} '}'
                  '${source.lastDay == null ? 'sans date de fin' : 'au ${formatDay(source.lastDay!)}'}.',
              action: ActionButton(
                label: 'Aller en ${day.year}',
                size: ControlSize.small,
                variant: Variant.outlined,
                onPressed: () => widget.onDay(day),
              ),
            ),
      if (found.places.length > _rows)
        InputField(
          label: 'Trouver un lieu',
          value: _name,
          onChanged: (text) => setState(() => _name = text ?? ''),
        ),
      if (places.isNotEmpty)
        Column(
          children: [
            for (final place in places.take(_rows))
              ListRow(
                label: formatPlace(place),
                detail:
                    '${placeLevelLabel(place.level)}, code ${place.code}'
                    '${place.point == null ? '. Pas de repère sur la carte.' : ''}',
                leading: Icon(
                  place.point == null
                      ? Icons.location_off_outlined
                      : Icons.place_outlined,
                ),
                trailing: Tag(formatNumber('${place.works}')),
                onTap: () => widget.works.openPlace(place),
              ),
          ],
        )
      else if (found.places.isNotEmpty)
        const Empty('Aucun lieu de ce nom.'),
      if (places.length > _rows)
        Text(
          '$_rows lieux affichés sur ${formatNumber('${places.length}')}, ceux qui ont '
          'le plus de projets.',
        ),
      for (final source in found.sources) _SourceCard(source),
    ];
  }

  /// The day of [source] closest to the one shown. Null if it covers it.
  DateTime? _nearest(WorkSource source) {
    final WorkSource(:firstDay, :lastDay) = source;
    final day = widget.works.day;
    if (firstDay != null && day.isBefore(firstDay)) return firstDay;
    if (lastDay != null && day.isAfter(lastDay)) return lastDay;
    return null;
  }
}

class _PlacePanel extends StatefulWidget {
  const _PlacePanel({super.key, required this.works, required this.place});

  final WorksController works;
  final WorkPlace place;

  @override
  State<_PlacePanel> createState() => _PlacePanelState();
}

class _PlacePanelState extends State<_PlacePanel> {
  /// A department can have 3,000 works: they are shown little by little.
  static const _step = 100;

  int _shown = _step;

  @override
  Widget build(BuildContext context) {
    final _PlacePanel(:works, :place) = widget;
    final found = works.works;
    return Panel(
      title: formatPlace(place),
      scrollable: true,
      actions: [
        ActionButton(
          label: 'Revenir à la liste',
          icon: Icons.close,
          iconOnly: true,
          variant: Variant.plain,
          tone: Tone.neutral,
          onPressed: works.close,
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(
            '${placeLevelLabel(place.level)}, code ${place.code}, '
            'au ${formatDay(works.day)}',
          ),
          if (works.search.isNotEmpty)
            Text('Seulement les titres avec : ${works.search}'),
          if (found.error case final error?)
            Failure(error: error, onRetry: works.retry)
          else if (found.value case final found?)
            ..._cards(found)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _cards(PlaceWorks found) {
    final _PlacePanel(:works, :place) = widget;
    if (found.works.isEmpty) {
      return const [Empty('Aucun travail trouvé à cette date.')];
    }
    final codes = {for (final work in found.works) work.source};
    return [
      if (place.level != 'address')
        const Notice(
          icon: Icons.info_outline,
          message: 'La source ne donne pas l’endroit exact des travaux, seulement ce lieu.',
        ),
      if (found.works.length > 1)
        const Notice(
          icon: Icons.info_outline,
          message:
              'Deux lignes peuvent décrire les mêmes travaux, par exemple deux tranches : '
              'ne les additionnez pas.',
        ),
      for (final work in found.works.take(_shown))
        _WorkCard(work, found.amountKinds),
      if (found.works.length > _shown) ...[
        Text(
          '$_shown projets affichés sur ${formatNumber('${found.works.length}')}. '
          'Cherchez un mot dans la liste des lieux pour en voir moins.',
        ),
        ActionButton(
          label: 'Afficher la suite',
          variant: Variant.outlined,
          onPressed: () => setState(() => _shown += _step),
        ),
      ],
      for (final source in works.places.value?.sources ?? const <WorkSource>[])
        if (codes.contains(source.code)) _SourceCard(source),
    ];
  }
}

class _WorkCard extends StatelessWidget {
  const _WorkCard(this.work, this.kinds);

  final Work work;
  final List<AmountKind> kinds;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    Widget detail(String text) =>
        Text(text, style: TextStyle(fontSize: 12, color: muted));
    final amounts = {for (final amount in work.amounts) amount.kind: amount};
    final hasCost = kinds.any(
      (kind) => kind.isCost && amounts.containsKey(kind.code),
    );
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(work.title, style: const TextStyle(fontWeight: FontWeight.w700)),
          if (!hasCost) const Tag('Coût non communiqué', tone: Tone.warning),
          for (final kind in kinds)
            if (amounts[kind.code] case final amount?)
              Tooltip(
                message: kind.description,
                child: Wrap(
                  spacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text('${kind.name} :'),
                    Text(
                      formatAmount(amount),
                      style: kind.isCost
                          ? const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                            )
                          : null,
                    ),
                  ],
                ),
              ),
          if (work.owner.isNotEmpty) detail('Porté par ${work.owner}'),
          if (work.contractors.isNotEmpty)
            detail(
              '${work.contractors.length > 1 ? 'Entreprises' : 'Entreprise'} : '
              '${work.contractors.map(contractorLabel).join(', ')}',
            ),
          if (work.program.isNotEmpty) detail('Programme : ${work.program}'),
          detail('Période : ${formatPeriod(work.period)}'),
          if (!work.period.certain)
            const Tag('Période incertaine à cette date', tone: Tone.warning),
        ],
      ),
    );
  }
}

class _SourceCard extends StatelessWidget {
  const _SourceCard(this.source);

  final WorkSource source;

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
