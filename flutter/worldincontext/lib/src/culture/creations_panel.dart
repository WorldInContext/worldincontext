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
      Made.all => '$title de toutes les époques',
      _ => '$title au ${formatDay(creations.day)}',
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
              'Dans ses frontières du ${formatDay(creations.day)}.',
              style: mutedStyle(context, 13),
            ),
        ] else
          const Text(
            'Choisissez un territoire sur la carte pour ne voir que ce qui s’y '
            'trouve.',
          ),
        SelectField<Made>(
          label: 'Époque',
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
              ? 'Rien de connu ici.'
              : 'Rien de connu à cette date.',
        ),
      ];
    }
    return [
      Text(formatCount(found.total, 'résultat', 'résultats'), style: bold),
      if (found.total > found.creations.length)
        Text(
          'Seuls les ${formatNumber('${found.creations.length}')} plus connus '
          'sont affichés.',
        ),
      const Notice(
        icon: Icons.info_outline,
        message:
            'Le lieu peut être celui de la découverte, le musée qui garde '
            'l’œuvre aujourd’hui, ou seulement son pays d’origine : la fiche '
            'le dit.',
      ),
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
            if (one.made.isNotEmpty) one.made,
            if (one.location.isNotEmpty) one.location,
            if (creations.made != Made.all && !one.certain) 'date incertaine',
            if (one.point == null) 'pas de repère sur la carte',
          ].join(' · '),
          leading: Icon(AppIcons.ofPeople(creations.domain)),
          onTap: () => creations.openCreation(one),
        ),
        label: 'Trouver un titre, un auteur ou un lieu',
        empty: 'Rien de ce titre, de cet auteur ou de ce lieu.',
        cut: (count) =>
            '${SearchList.most} résultats affichés sur '
            '${formatNumber('$count')}, les plus connus.',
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
      formatCount(authors.length - most, 'autre', 'autres'),
  ].join(', ');
}

String _placeLabel(String kind) => switch (kind) {
  'made' => 'Lieu de création ou de découverte',
  'site' => 'Se trouve à',
  'kept' => 'Conservé aujourd’hui à',
  'country' => 'Pays d’origine',
  _ => 'Lieu',
};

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
      IconAction(Icons.close, 'Revenir à la liste', onPressed: creations.close),
    ],
    child: CreationView(
      creation: creation,
      sources: creations.creations.value?.sources ?? const [],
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
      if (creation.made.isNotEmpty) Text('Date : ${creation.made}'),
      if (creation.movement.isNotEmpty)
        Text('Mouvement : ${creation.movement}'),
      if (creation.location.isNotEmpty)
        Text('${_placeLabel(creation.placeKind)} : ${creation.location}'),
      if (creation.authors.isNotEmpty)
        Surface(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Semantics(header: true, child: const Text('Par', style: bold)),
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
          child: SourceLink(creation.url, label: 'Voir sa page'),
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
      builder: (_, life) => life == null
          ? const Empty('Sa vie n’est pas encore racontée ici.')
          : LifeView(life),
    ),
  );
}
