import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../format.dart';
import '../icons.dart';
import '../parts.dart';
import 'people_api.dart';
import 'people_controller.dart';

/// The person that is open, or the list of those of the day.
class PeoplePanel extends StatelessWidget {
  const PeoplePanel({super.key, required this.people, required this.title});

  final PeopleController people;

  /// The name of the domain.
  final String title;

  @override
  Widget build(BuildContext context) => switch (people.open) {
    // The key starts each person at the top.
    final person? => _PersonPanel(
      key: ValueKey(person.code),
      people: people,
      person: person,
    ),
    null => _ListPanel(people: people, title: title),
  };
}

class _ListPanel extends StatelessWidget {
  const _ListPanel({required this.people, required this.title});

  final PeopleController people;
  final String title;

  @override
  Widget build(BuildContext context) => Panel(
    title: switch (people.lives) {
      Lives.day => '$title au ${formatDay(people.day)}',
      Lives.all => '$title de toutes les époques',
    },
    scrollable: true,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (people.territory case final territory?) ...[
          BackToWorld(
            formatNames(territory.names),
            onPressed: () => people.lookIn(null),
          ),
          if (people.lives == Lives.all)
            Text(
              'Dans ses frontières du ${formatDay(people.day)}.',
              style: mutedStyle(context, 13),
            ),
        ] else
          const Text(
            'Choisissez un territoire sur la carte pour ne voir que ses '
            'personnalités.',
          ),
        SelectField<Lives>(
          label: 'Qui',
          value: people.lives,
          options: [
            for (final lives in Lives.values) Option(lives, lives.label),
          ],
          onChanged: (lives) => people.choose(lives: lives),
        ),
        SelectField<LifePlace>(
          label: 'Où les placer',
          value: people.place,
          options: [
            for (final place in LifePlace.values) Option(place, place.label),
          ],
          onChanged: (place) => people.choose(place: place),
        ),
        if (people.people.error case final error?)
          Failure(error: error, onRetry: people.retry)
        else if (people.people.value case final found?)
          ..._found(found)
        else
          const Waiting(),
      ],
    ),
  );

  List<Widget> _found(KnownPeople found) {
    if (found.people.isEmpty) {
      return [
        Empty(
          people.lives == Lives.day
              ? 'Aucune personne connue à cette date.'
              : 'Aucune personne connue.',
        ),
      ];
    }
    return [
      if (found.description case final description? when description.isNotEmpty)
        Text(description),
      Text(
        formatCount(found.total, 'personne connue', 'personnes connues'),
        style: bold,
      ),
      if (found.total > found.people.length)
        Text(
          'Seules les ${formatNumber('${found.people.length}')} plus connues '
          'sont affichées.',
        ),
      const Notice(
        icon: Icons.info_outline,
        message:
            'Le lieu ne dit pas la nationalité. Une zone vide ne veut pas dire '
            'que personne de connu n’y a vécu.',
      ),
      SearchList(
        controller: people,
        items: found.people,
        textOf: (person) =>
            '${person.name} ${person.description} ${person.location}',
        row: (person) => ListRow(
          label: person.name,
          detail: [
            if (person.description.isNotEmpty) person.description,
            if (formatLife(person.born, person.died) case final life
                when life.isNotEmpty)
              life,
            if (person.location.isNotEmpty)
              '${stepLabel(person.placeKind)} : ${person.location}',
            if (people.lives == Lives.day && !person.certain) 'date incertaine',
            if (person.point == null) 'pas de repère sur la carte',
          ].join(' · '),
          leading: const Icon(AppIcons.person),
          onTap: () => people.openPerson(person),
        ),
        label: 'Trouver un nom, un métier ou une ville',
        empty: 'Personne de ce nom, de ce métier ou de cette ville.',
        cut: (count) =>
            '${SearchList.most} personnes affichées sur '
            '${formatNumber('$count')}, les plus connues.',
      ),
      for (final source in found.sources) SourceCard(source),
    ];
  }
}

/// `1867 – 1934`, `né en` being left out: French would need to know a gender.
String formatLife(String born, String died) => switch ((born, died)) {
  ('', '') => '',
  (_, '') => 'naissance : $born',
  ('', _) => 'mort : $died',
  _ => '$born – $died',
};

String stepLabel(String kind) => switch (kind) {
  'birth' => 'Naissance',
  'study' => 'Études',
  'work' => 'Travail',
  'residence' => 'Résidence',
  'award' => 'Prix ou distinction',
  'death' => 'Mort',
  _ => 'Étape',
};

IconData _stepIcon(String kind) => switch (kind) {
  'study' => AppIcons.education,
  'work' => AppIcons.employment,
  'residence' => Icons.home_outlined,
  'award' => Icons.emoji_events_outlined,
  _ => AppIcons.person,
};

class _PersonPanel extends StatelessWidget {
  const _PersonPanel({super.key, required this.people, required this.person});

  final PeopleController people;
  final Personality person;

  @override
  Widget build(BuildContext context) {
    final detail = people.detail;
    final life = formatLife(person.born, person.died);
    return Panel(
      title: person.name,
      scrollable: true,
      actions: [
        IconAction(Icons.close, 'Revenir à la liste', onPressed: people.close),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (person.description.isNotEmpty) Text(sentence(person.description)),
          if (life.isNotEmpty) Text(sentence(life), style: bold),
          if (detail.error case final error?)
            Failure(error: error, onRetry: people.retry)
          else if (detail.value case final known?) ...[
            if (known.steps.any((step) => step.point != null))
              const Text('La carte montre les lieux de sa vie.'),
            LifeView(known),
          ] else
            const Waiting(),
        ],
      ),
    );
  }
}

/// The steps of a life, and who tells them.
class LifeView extends StatelessWidget {
  const LifeView(this.known, {super.key});

  final PersonDetail known;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 12,
    children: [
      for (final note in known.notes)
        if (known.sources.where((source) => source.code == note.source)
            case final sources when sources.isNotEmpty)
          Surface(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 8,
              children: [
                Semantics(
                  header: true,
                  child: Text(sources.first.publisher, style: bold),
                ),
                Text(sentence(note.text)),
                SourceLink(note.url, label: 'Voir la notice'),
              ],
            ),
          ),
      ..._steps(),
      if (known.creations.isNotEmpty) _Creations(known.creations),
      if (known.url.isNotEmpty)
        Align(
          alignment: Alignment.centerLeft,
          child: SourceLink(known.url, label: 'Voir sa page'),
        ),
      for (final source in known.sources) SourceCard(source),
    ],
  );

  List<Widget> _steps() {
    bool isAward(LifeStep step) => step.kind == 'award';
    final dated = known.steps.where((step) => step.isDated && !isAward(step));
    final undated = known.steps.where(
      (step) => !step.isDated && !isAward(step),
    );
    final awards = known.steps.where(isAward);
    return [
      for (final (title, steps) in [
        ('Son parcours', dated),
        ('Sans date connue', undated),
        ('Prix et distinctions', awards),
      ])
        if (steps.isNotEmpty)
          Surface(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: [
                Semantics(header: true, child: Text(title, style: bold)),
                for (final step in steps) _StepRow(step),
              ],
            ),
          ),
    ];
  }
}

class _Creations extends StatelessWidget {
  const _Creations(this.creations);

  final List<PersonCreation> creations;

  @override
  Widget build(BuildContext context) => Surface(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        Semantics(
          header: true,
          child: const Text('Ses découvertes et ses œuvres', style: bold),
        ),
        for (final one in creations)
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 10,
            children: [
              ExcludeSemantics(
                child: Icon(AppIcons.ofPeople(one.domain), size: 20),
              ),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(one.name),
                    if ([
                          if (one.made.isNotEmpty) one.made,
                          if (one.description.isNotEmpty) one.description,
                        ]
                        case final told when told.isNotEmpty)
                      Muted(told.join(' · '), size: 13),
                  ],
                ),
              ),
            ],
          ),
      ],
    ),
  );
}

class _StepRow extends StatelessWidget {
  const _StepRow(this.step);

  final LifeStep step;

  @override
  Widget build(BuildContext context) {
    final named = step.title.isNotEmpty;
    final when = formatStep(step);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 10,
      children: [
        ExcludeSemantics(child: Icon(_stepIcon(step.kind), size: 20)),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                named
                    ? step.title
                    : [
                        stepLabel(step.kind),
                        if (step.location.isNotEmpty) step.location,
                      ].join(' : '),
              ),
              Muted(
                [
                  if (named && step.kind != 'award') stepLabel(step.kind),
                  if (step.detail.isNotEmpty) step.detail,
                  if (named && step.location.isNotEmpty) step.location,
                  ?when,
                ].join(' · '),
                size: 13,
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// When a step was. Null if nobody says it.
String? formatStep(LifeStep step) => switch (step.kind) {
  // They last a moment: their end says nothing.
  'birth' || 'death' || 'award' => formatMoment(step.from),
  _ => formatStudyDates(step.from, step.to),
};
