import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../config.dart';
import '../format.dart';
import '../parts.dart';
import 'works_controller.dart';

/// How each nature is written.
class WorkTexts {
  const WorkTexts._({
    required this.choice,
    required this.title,
    required this.one,
    required this.many,
    required this.none,
    required this.holder,
    required this.holders,
  });

  final String choice, title, one, many, none;

  /// Who receives the money.
  final String holder, holders;

  static WorkTexts of(WorkNature nature) => switch (nature) {
    WorkNature.works => const WorkTexts._(
      choice: 'Travaux',
      title: 'Travaux publics',
      one: 'projet',
      many: 'projets',
      none: 'Aucun travail',
      holder: 'Entreprise',
      holders: 'Entreprises',
    ),
    WorkNature.purchases => const WorkTexts._(
      choice: 'Achats',
      title: 'Achats publics',
      one: 'marché',
      many: 'marchés',
      none: 'Aucun marché',
      holder: 'Entreprise',
      holders: 'Entreprises',
    ),
    WorkNature.grants => const WorkTexts._(
      choice: 'Subventions',
      title: 'Subventions',
      one: 'versement',
      many: 'versements',
      none: 'Aucune subvention',
      holder: 'Association',
      holders: 'Associations',
    ),
  };
}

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

  void _choose(WorkNature nature) {
    setState(() => _search = '');
    widget.works.choose(nature);
  }

  void _find(String search) {
    setState(() => _search = search);
    widget.works.searchFor(search.trim());
  }

  @override
  Widget build(BuildContext context) {
    final works = widget.works;
    return Panel(
      title: '${WorkTexts.of(works.nature).title} au ${formatDay(works.day)}',
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          _Choices(
            choices: [
              for (final nature in WorkNature.values)
                (label: WorkTexts.of(nature).choice, value: nature),
            ],
            chosen: works.nature,
            onChosen: _choose,
          ),
          InputField(
            label: 'Chercher dans les titres',
            hint: workSearches[works.nature]!.first.search.split(',').first,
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
          _Choices(
            choices: [
              (label: 'Tout', value: ''),
              for (final (:label, :search) in workSearches[works.nature]!)
                (label: label, value: search),
            ],
            chosen: works.search,
            onChosen: _find,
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
    final texts = WorkTexts.of(widget.works.nature);
    if (found.sources.isEmpty) {
      return [Empty('${texts.none} dans les données.')];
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
        Empty('${texts.none} à cette date.')
      else ...[
        Text(
          '${formatCount(found.count, texts.one, texts.many)} dans '
          '${formatCount(found.places.length, 'lieu', 'lieux')}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        if (found.withoutPlace > 0)
          Text(
            '${formatCount(found.withoutPlace, '${texts.one} n’a', '${texts.many} n’ont')} '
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
          'le plus de ${texts.many}.',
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
    final texts = WorkTexts.of(works.nature);
    if (found.works.isEmpty) {
      return [Empty('${texts.none} à cette date.')];
    }
    final codes = {for (final work in found.works) work.source};
    return [
      if (place.level != 'address')
        const Notice(
          icon: Icons.info_outline,
          message: 'La source ne donne pas l’endroit exact, seulement ce lieu.',
        ),
      if (works.nature != WorkNature.grants && found.works.length > 1)
        Notice(
          icon: Icons.info_outline,
          message: works.nature == WorkNature.works
              ? 'Deux lignes peuvent décrire les mêmes travaux, par exemple deux tranches : '
                    'ne les additionnez pas.'
              : 'Deux lignes peuvent décrire le même marché, par exemple deux lots : '
                    'ne les additionnez pas.',
        ),
      for (final work in found.works.take(_shown))
        _WorkCard(work, found.amountKinds, works.nature),
      if (found.works.length > _shown) ...[
        Text(
          '$_shown ${texts.many} affichés sur ${formatNumber('${found.total}')}. '
          'Cherchez un mot dans la liste des lieux pour en voir moins.',
        ),
        ActionButton(
          label: 'Afficher la suite',
          variant: Variant.outlined,
          onPressed: () => setState(() => _shown += _step),
        ),
      ],
      if (found.works.length <= _shown && found.total > found.works.length)
        Text(
          'Les ${formatNumber('${found.works.length}')} montants les plus élevés sur '
          '${formatNumber('${found.total}')} ${texts.many}.',
        ),
      for (final source in works.places.value?.sources ?? const <WorkSource>[])
        if (codes.contains(source.code)) _SourceCard(source),
    ];
  }
}

class _Choices<T> extends StatelessWidget {
  const _Choices({
    required this.choices,
    required this.chosen,
    required this.onChosen,
  });

  final List<({String label, T value})> choices;
  final T chosen;
  final ValueChanged<T> onChosen;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 8,
    children: [
      for (final (:label, :value) in choices)
        Semantics(
          selected: value == chosen,
          child: ActionButton(
            label: label,
            size: ControlSize.small,
            variant: value == chosen ? Variant.filled : Variant.outlined,
            tone: value == chosen ? Tone.primary : Tone.neutral,
            onPressed: () => onChosen(value),
          ),
        ),
    ],
  );
}

class _WorkCard extends StatelessWidget {
  const _WorkCard(this.work, this.kinds, this.nature);

  final Work work;
  final List<AmountKind> kinds;
  final WorkNature nature;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    Widget detail(String text) =>
        Text(text, style: TextStyle(fontSize: 12, color: muted));
    final amounts = {for (final amount in work.amounts) amount.kind: amount};
    final texts = WorkTexts.of(nature);
    final isGrant = nature == WorkNature.grants;
    final hasCost = kinds.any(
      (kind) => kind.isCost && amounts.containsKey(kind.code),
    );
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(work.title, style: const TextStyle(fontWeight: FontWeight.w700)),
          if (!hasCost && !isGrant)
            const Tag('Coût non communiqué', tone: Tone.warning),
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
                      style: kind.isCost || isGrant
                          ? const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                            )
                          : null,
                    ),
                  ],
                ),
              ),
          if (work.owner.isNotEmpty)
            detail(
              isGrant ? 'Payeur : ${work.owner}' : 'Porté par ${work.owner}',
            ),
          if (work.contractors.isNotEmpty)
            detail(
              '${work.contractors.length > 1 ? texts.holders : texts.holder} : '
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
