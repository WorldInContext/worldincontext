import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../address.dart';
import '../api.dart';
import '../format.dart';
import '../icons.dart';
import '../languages.dart';
import '../parts.dart';
import '../politics/politics_view.dart';
import '../sharing.dart';
import 'creations_api.dart';
import 'creations_controller.dart';
import 'people_api.dart';
import 'people_panel.dart';

/// The creation that is open, or the list of those of the day.
class CreationsPanel extends StatelessWidget {
  const CreationsPanel({
    super.key,
    required this.creations,
    required this.title,
  });

  final CreationsController creations;

  /// The name of the domain.
  final String title;

  @override
  Widget build(BuildContext context) => switch (creations.open) {
    // The key starts each creation at the top.
    final creation? => _CreationPanel(
      key: ValueKey(creation.code),
      creations: creations,
      creation: creation,
    ),
    null => _ListPanel(creations: creations, title: title),
  };
}

class _ListPanel extends StatelessWidget {
  const _ListPanel({required this.creations, required this.title});

  final CreationsController creations;
  final String title;

  @override
  Widget build(BuildContext context) => Panel(
    title: switch (creations.made) {
      Made.all => texts.titleOfAllTimes(title),
      _ => texts.titleOn(title, formatDay(creations.day)),
    },
    scrollable: true,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (creations.territory case final territory?) ...[
          BackToWorld(
            formatNames(territory.names),
            onPressed: () => creations.lookIn(null),
          ),
          if (creations.made == Made.all)
            Text(
              texts.insideBordersOf(formatDay(creations.day)),
              style: mutedStyle(context, 13),
            ),
        ] else
          Text(texts.creationsChoose),
        SelectField<Made>(
          label: texts.period,
          value: creations.made,
          options: [for (final made in Made.values) Option(made, made.label)],
          onChanged: creations.choose,
        ),
        if (creations.creations.error case final error?)
          Failure(error: error, onRetry: creations.retry)
        else if (creations.creations.value case final found?)
          ..._found(found)
        else
          const Waiting(),
      ],
    ),
  );

  List<Widget> _found(KnownCreations found) {
    if (found.creations.isEmpty) {
      return [
        Empty(
          creations.made == Made.all
              ? texts.creationsNone
              : texts.creationsNoneThen,
        ),
      ];
    }
    return [
      Text(counted(found.total, texts.creationsCount), style: bold),
      if (found.total > found.creations.length)
        Text(texts.creationsCut(formatNumber('${found.creations.length}'))),
      Notice(icon: Icons.info_outline, message: texts.creationsPlaceNote),
      SearchList(
        controller: creations,
        items: found.creations,
        textOf: (one) => [
          one.name,
          one.description,
          one.location,
          one.movement,
          for (final author in one.authors) author.name,
        ].join(' '),
        row: (one) => ListRow(
          label: one.name,
          detail: [
            if (one.authors.isNotEmpty) _authors(one.authors),
            if (one.made.isNotEmpty) formatWrittenDate(one.made),
            if (one.location.isNotEmpty) one.location,
            if (creations.made != Made.all && !one.certain) texts.uncertainDate,
            if (one.point == null) texts.noMark,
          ].join(' · '),
          leading: Icon(AppIcons.ofPeople(creations.domain)),
          onTap: () => creations.openCreation(one),
        ),
        label: texts.creationFind,
        empty: texts.creationNotFound,
        cut: (count) =>
            texts.creationsSearchCut(SearchList.most, formatNumber('$count')),
      ),
      for (final source in found.sources) SourceCard(source),
    ];
  }
}

/// The first ones, and how many others there are.
String _authors(List<Author> authors) {
  const most = 3;
  return [
    for (final author in authors.take(most)) author.name,
    if (authors.length > most)
      counted(authors.length - most, texts.othersCount),
  ].join(', ');
}

class _CreationPanel extends StatelessWidget {
  const _CreationPanel({
    super.key,
    required this.creations,
    required this.creation,
  });

  final CreationsController creations;
  final Creation creation;

  @override
  Widget build(BuildContext context) => Panel(
    title: creation.name,
    scrollable: true,
    actions: [
      IconAction(Icons.close, texts.backToList, onPressed: creations.close),
    ],
    child: CreationView(
      creation: creation,
      sources: [
        for (final source in creations.creations.value?.sources ?? <Source>[])
          if (source.code == creation.source) source,
      ],
      lives: creations.lives,
    ),
  );
}

/// Opens a creation, even if the map does not show it.
void openCreation(
  BuildContext context,
  CreationsApi api,
  PeopleApi lives,
  String code,
) => showModal<void>(
  context,
  name: WindowAddress.creation(code),
  title: texts.searchKind('creation'),
  maxWidth: 720,
  headerActions: const [ShareButton(iconOnly: true)],
  builder: (_) => PoliticsLoader(
    load: () => api.find(code),
    builder: (_, told) => told == null
        ? Empty(texts.creationUnknown)
        : CreationView(
            creation: told.creation,
            sources: told.sources,
            lives: lives,
            showsName: true,
          ),
  ),
);

/// What is known of a discovery or a work, and its authors.
class CreationView extends StatelessWidget {
  const CreationView({
    super.key,
    required this.creation,
    required this.sources,
    required this.lives,
    this.showsName = false,
  });

  final Creation creation;
  final List<Source> sources;

  /// Tells the life of the authors.
  final PeopleApi lives;

  /// When nothing above says it.
  final bool showsName;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 12,
    children: [
      if (showsName) Text(creation.name, style: bold),
      if (creation.description.isNotEmpty) Text(sentence(creation.description)),
      if (creation.made.isNotEmpty)
        Text(texts.dateIs(formatWrittenDate(creation.made))),
      if (creation.movement.isNotEmpty)
        Text(texts.movementIs(creation.movement)),
      if (creation.location.isNotEmpty)
        Text(
          texts.labelled(
            texts.creationPlace(creation.placeKind),
            creation.location,
          ),
        ),
      if (creation.authors.isNotEmpty)
        Surface(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Semantics(header: true, child: Text(texts.madeBy, style: bold)),
              for (final author in creation.authors)
                ListRow(
                  label: author.name,
                  leading: const Icon(AppIcons.person),
                  onTap: () => _openLife(context, author),
                ),
            ],
          ),
        ),
      if (creation.url.isNotEmpty)
        Align(
          alignment: Alignment.centerLeft,
          child: SourceLink(creation.url, label: texts.seeCreationPage),
        ),
      for (final source in sources) SourceCard(source),
    ],
  );

  void _openLife(BuildContext context, Author author) => showModal<void>(
    context,
    name: WindowAddress.person('wikidata', author.code),
    title: author.name,
    maxWidth: 720,
    headerActions: const [ShareButton(iconOnly: true)],
    builder: (_) => PoliticsLoader(
      load: () => lives.find(author.code),
      builder: (_, life) =>
          life == null ? Empty(texts.lifeNotTold) : LifeView(life),
    ),
  );
}
