import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';

import '../address.dart';
import '../culture/people_api.dart';
import '../culture/people_panel.dart';
import '../format.dart';
import '../freshness.dart';
import '../languages.dart';
import 'laws_view.dart';
import '../parts.dart';
import '../sharing.dart';
import 'politics_api.dart';

/// The code of the topic of the ballots, in what is known of a source.
const ballotsTopic = 'ballots';

/// Shows what [load] gives, and lets the user try again.
class PoliticsLoader<T> extends StatefulWidget {
  const PoliticsLoader({
    super.key,
    required this.load,
    required this.builder,
    this.absent,
    this.failed,
  });

  final Future<T> Function() load;
  final Widget Function(BuildContext context, T value) builder;

  /// Code of the error that means that there is nothing to show.
  final String? absent;

  /// What to say of a failure, when it is not about politics.
  final String? failed;

  @override
  State<PoliticsLoader<T>> createState() => _PoliticsLoaderState<T>();
}

class _PoliticsLoaderState<T> extends State<PoliticsLoader<T>> {
  late Future<T> _answer = widget.load();

  @override
  Widget build(BuildContext context) => FutureBuilder(
    future: _answer,
    builder: (context, answer) {
      if (answer.connectionState != ConnectionState.done) {
        return Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: CircularProgressIndicator(semanticsLabel: texts.loading),
          ),
        );
      }
      if (answer.error case ApiErrorResponse(:final code)
          when code == widget.absent) {
        return const SizedBox.shrink();
      }
      if (answer.hasError) {
        return RetryNotice(
          message: widget.failed ?? texts.politicsFailed,
          onRetry: () => setState(() => _answer = widget.load()),
        );
      }
      return widget.builder(context, answer.data as T);
    },
  );
}

/// The chambers of a territory: their last ballots and their sittings. Nothing without any.
class PoliticsSection extends StatelessWidget {
  PoliticsSection({
    required this.api,
    required this.territoryId,
    required this.day,
    required this.lastDay,
    required this.onDay,
  }) : super(key: ValueKey((territoryId, day)));

  final PoliticsApi api;
  final String territoryId;
  final DateTime day;

  /// The latest day that can be consulted.
  final DateTime lastDay;
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => PoliticsLoader(
    load: () => api.chambers(territoryId, day: day),
    absent: 'profile_unavailable',
    builder: (context, chambers) => Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        for (final chamber in chambers)
          _ChamberCard(
            api: api,
            chamber: chamber,
            day: day,
            lastDay: lastDay,
            onDay: onDay,
          ),
      ],
    ),
  );
}

class _ChamberCard extends StatelessWidget {
  const _ChamberCard({
    required this.api,
    required this.chamber,
    required this.day,
    required this.lastDay,
    required this.onDay,
  });

  final PoliticsApi api;
  final Chamber chamber;
  final DateTime day;

  /// The latest day that can be consulted.
  final DateTime lastDay;
  final ValueChanged<DateTime> onDay;

  Widget _sitting(BuildContext context, Sitting sitting) => ListRow(
    label: sitting.title.isEmpty ? _kind(sitting.kind) : sitting.title,
    detail:
        '${DateFormat(sitting.timeKnown ? 'EEEE d MMMM, HH:mm' : 'EEEE d MMMM', language.code).format(sitting.startsAt.toLocal())}'
        ' · ${_status(sitting.status)}',
    trailing: const Icon(Icons.chevron_right),
    onTap: () => showModal<void>(
      context,
      title: _kind(sitting.kind),
      maxWidth: 720,
      builder: (_) => _SittingView(api: api, chamber: chamber, of: sitting),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final Chamber(:ballots, :ballotsOn, :sittings) = chamber;
    final others = [
      for (final sitting in sittings)
        if (sitting.kind != 'plenary') sitting,
    ];
    Widget step(String label, IconData icon, DateTime? target) => IconAction(
      icon,
      label,
      onPressed: target == null ? null : () => onDay(target),
    );
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 8,
        children: [
          Text(chamber.name, style: bold),
          if (chamber.legislature case final legislature?) Text(legislature),
          ...freshnessNotes([
            for (final ballot in ballots) ballot.source,
          ], topic: ballotsTopic),
          if (sittings.isNotEmpty) ...[
            Text(texts.sittingsFrom, style: bold),
            if (sittings.any((sitting) => sitting.timeKnown))
              Text(texts.yourTime),
            for (final sitting in sittings)
              if (sitting.kind == 'plenary') _sitting(context, sitting),
            if (others.isNotEmpty)
              ListRow(
                label: texts.otherMeetings,
                detail: texts.inThisPeriod(others.length),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => showModal<void>(
                  context,
                  title: texts.otherMeetings,
                  maxWidth: 720,
                  builder: (context) => Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 8,
                    children: [
                      for (final sitting in others) _sitting(context, sitting),
                    ],
                  ),
                ),
              ),
          ],
          Row(
            children: [
              Expanded(
                child: Text(
                  ballotsOn == null
                      ? texts.ballotsNone
                      : texts.ballotsOn(formatDay(ballotsOn)),
                  style: bold,
                ),
              ),
              step(
                texts.ballotsPrevious,
                Icons.chevron_left,
                chamber.previousBallotsOn,
              ),
              step(
                texts.ballotsNext,
                Icons.chevron_right,
                chamber.nextBallotsOn,
              ),
              step(
                texts.ballotsLast,
                Icons.last_page,
                chamber.nextBallotsOn == null ? null : lastDay,
              ),
            ],
          ),
          for (final ballot in ballots)
            ListRow(
              label: ballot.title,
              detail: tallyLabel(ballot.tally),
              trailing: OutcomeTag(ballot.outcome),
              onTap: () => openBallot(
                context,
                api,
                ballot.id,
                day,
                number: ballot.number,
              ),
            ),
        ],
      ),
    );
  }
}

void openBallot(
  BuildContext context,
  PoliticsApi api,
  String id,
  DateTime day, {
  int? number,
}) => showModal<void>(
  context,
  name: WindowAddress.ballot(id),
  title: number == null ? texts.ballot : texts.ballotNumber(number),
  maxWidth: 720,
  headerActions: const [ShareButton(iconOnly: true)],
  builder: (_) => PoliticsLoader(
    load: () => api.ballot(id),
    builder: (_, ballot) => BallotView(api: api, ballot: ballot, day: day),
  ),
);

/// Opens what is known of someone, with [more] after it.
void openPerson(
  BuildContext context,
  PoliticsApi api,
  Person person,
  DateTime day, {
  List<Widget> more = const [],
}) => showModal<void>(
  context,
  name: WindowAddress.person(person.scheme, person.code),
  title: person.name,
  maxWidth: 720,
  headerActions: const [ShareButton(iconOnly: true)],
  builder: (_) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      _PersonFile(api: api, person: person, day: day),
      ...more,
    ],
  ),
);

/// The same from an address, that has no name.
void _openPersonOf(
  BuildContext context,
  PoliticsApi api,
  PeopleApi people,
  String scheme,
  String code,
  DateTime day,
) => showModal<void>(
  context,
  name: WindowAddress.person(scheme, code),
  title: texts.person,
  maxWidth: 720,
  headerActions: const [ShareButton(iconOnly: true)],
  builder: (_) => PoliticsLoader(
    load: () async {
      final person = await api.person(scheme, code);
      // Someone can be known for something else than politics.
      final life = person == null && scheme == 'wikidata'
          ? await people.find(code)
          : null;
      return (person, life);
    },
    builder: (_, found) => switch (found) {
      (final person?, _) => _Named(
        person.name,
        child: _PersonFile(api: api, person: person, day: day),
      ),
      (_, final life?) => _Named(life.name, child: LifeView(life)),
      _ => Empty(texts.personUnknown),
    },
  ),
);

/// What someone did in politics, then their life if they are known for more than that.
class _PersonFile extends StatelessWidget {
  const _PersonFile({
    required this.api,
    required this.person,
    required this.day,
  });

  final PoliticsApi api;
  final Person person;
  final DateTime day;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      PersonPolitics(api: api, person: person, day: day),
      PoliticsLoader(
        load: () => api.besides(person),
        builder: (_, known) => switch (known.life) {
          final life? => LifeView(life),
          null => ItemLinks(known.item),
        },
      ),
    ],
  );
}

class _Named extends StatelessWidget {
  const _Named(this.name, {required this.child});

  final String name;
  final Widget child;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      Text(
        name,
        style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
      ),
      child,
    ],
  );
}

/// Opens the window of an address. Nothing if this version does not know it.
void openWindow(
  BuildContext context,
  PoliticsApi api,
  PeopleApi people,
  String window,
  DateTime day,
) {
  final cut = window.indexOf(':');
  final key = window.substring(cut + 1);
  final slash = key.indexOf('/');
  switch (cut < 0 ? '' : window.substring(0, cut)) {
    case 'ballot' when key.isNotEmpty:
      openBallot(context, api, key, day);
    case 'text' when slash > 0 && slash < key.length - 1:
      openText(
        context,
        api,
        key.substring(0, slash),
        key.substring(slash + 1),
        day,
      );
    case 'person' when slash > 0 && slash < key.length - 1:
      _openPersonOf(
        context,
        api,
        people,
        key.substring(0, slash),
        key.substring(slash + 1),
        day,
      );
  }
}

/// What is known of a ballot, down to the vote of each person.
class BallotView extends StatelessWidget {
  const BallotView({
    super.key,
    required this.api,
    required this.ballot,
    required this.day,
  });

  final PoliticsApi api;
  final Ballot ballot;
  final DateTime day;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Text(ballot.summary.title, style: bold),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            OutcomeTag(ballot.summary.outcome),
            Tag(formatDay(ballot.heldOn)),
            if (ballot.kind.isNotEmpty) Tag(ballot.kind),
          ],
        ),
        Text(tallyLabel(ballot.summary.tally)),
        if ((ballot.textChamber, ballot.textCode) case (
          final chamber?,
          final code?,
        ))
          ListRow(
            label: texts.votedText,
            detail: texts.votedTextDetail,
            leading: const Icon(Icons.article_outlined),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => openText(context, api, chamber, code, day),
          ),
        if (ballot.required case final votes?) Text(texts.votesNeeded(votes)),
        if (ballot.detail != 'full')
          Notice(
            icon: Icons.info_outline,
            message: ballot.detail == 'dissenters'
                ? texts.ballotDissenters
                : texts.ballotNoNames,
          ),
        for (final group in ballot.groups)
          _GroupTile(
            group: group,
            votes: [
              for (final vote in ballot.votes)
                if (vote.group == group.code) vote,
            ],
            onPerson: (vote) => _open(context, vote),
          ),
        for (final vote in ballot.votes)
          if (!ballot.groups.any((group) => group.code == vote.group))
            _PersonRow(vote: vote, onTap: () => _open(context, vote)),
        Text(
          '${texts.sourceIs(ballot.publisher)}. ${texts.license(ballot.license)}',
        ),
        FreshnessNote(ballot.summary.source, topic: ballotsTopic),
        SourceLink(ballot.url),
      ],
    );
  }

  void _open(BuildContext context, Vote person) =>
      openPerson(context, api, person, day);
}

/// The roles of someone, what they declared of their interests, and their last votes.
class PersonPolitics extends StatelessWidget {
  PersonPolitics({required this.api, required this.person, required this.day})
    : super(key: ValueKey((person.scheme, person.code, day)));

  final PoliticsApi api;
  final Person person;
  final DateTime day;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      PoliticsLoader(
        load: () => api.career(person, day: day),
        builder: (context, roles) => roles.isEmpty
            ? const SizedBox.shrink()
            : _CareerSummary(person: person, roles: roles, day: day),
      ),
      PoliticsLoader(
        load: () => api.declaration(person, day: day),
        absent: 'declaration_not_found',
        builder: (context, declaration) => ListRow(
          label: texts.interests,
          detail: texts.interestsDetail(
            declaration.interests.length,
            formatDay(declaration.filedOn),
          ),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => showModal<void>(
            context,
            title: texts.interestsOf(person.name),
            maxWidth: 720,
            builder: (_) => _DeclarationView(declaration),
          ),
        ),
      ),
      _votes(),
    ],
  );

  Widget _votes() => PoliticsLoader(
    load: () => api.votes(person, until: day),
    // Most leaders never voted in a chamber that is known here.
    builder: (_, votes) => votes.isEmpty
        ? const SizedBox.shrink()
        : Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 8,
            children: [
              Text(texts.lastVotesUntil(formatDay(day))),
              ...freshnessNotes([
                for (final vote in votes) vote.source,
              ], topic: ballotsTopic),
              Notice(icon: Icons.info_outline, message: texts.voteMissingWhy),
              for (final vote in votes)
                ListRow(
                  label: vote.title,
                  detail: [
                    formatDay(vote.heldOn),
                    ?vote.group,
                    if (vote.intended.isNotEmpty) _intended(vote.intended),
                  ].join(' · '),
                  trailing: _Position(vote.position),
                ),
            ],
          ),
  );
}

/// The main roles of the day, the studies, and a way to all the others.
class _CareerSummary extends StatelessWidget {
  const _CareerSummary({
    required this.person,
    required this.roles,
    required this.day,
  });

  final Person person;
  final List<CareerRole> roles;
  final DateTime day;

  @override
  Widget build(BuildContext context) {
    // An office says more than the party or the group of its holder.
    final held = [
      for (final isMember in const [false, true])
        for (final role in roles)
          if (role.isMain &&
              role.heldOn(day) &&
              (role.role == 'member') == isMember)
            role,
    ];
    final studies = roles.where((role) => role.isStudy).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        if (held.isNotEmpty) ...[
          Text(texts.titleOn(texts.offices, formatDay(day)), style: bold),
          for (final role in held) _RoleRow(role),
        ],
        if (studies.isNotEmpty) ...[
          Text(texts.studies, style: bold),
          for (final study in studies) _StudyRow(study),
        ],
        ListRow(
          label: texts.career,
          detail: [
            counted(roles.length - studies.length, texts.officesCount),
            if (studies.isNotEmpty) counted(studies.length, texts.studiesCount),
          ].join(' · '),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => showModal<void>(
            context,
            title: texts.careerOf(person.name),
            maxWidth: 720,
            builder: (_) => _CareerView(roles),
          ),
        ),
      ],
    );
  }
}

class _CareerView extends StatelessWidget {
  const _CareerView(this.roles);

  final List<CareerRole> roles;

  @override
  Widget build(BuildContext context) {
    final studies = roles.where((role) => role.isStudy).toList();
    // Several roles come from the same source.
    final sources = {for (final role in roles) role.source.name: role.source};
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        for (final (title, isMain) in [
          (texts.mainOffices, true),
          (texts.otherOffices, false),
        ])
          if (roles
                  .where((role) => role.isMain == isMain && !role.isStudy)
                  .toList()
              case final some when some.isNotEmpty) ...[
            Text('$title (${some.length})', style: bold),
            for (final role in some) _RoleRow(role),
          ],
        if (studies.isNotEmpty) ...[
          Text('${texts.studies} (${studies.length})', style: bold),
          for (final study in studies) _StudyRow(study),
        ],
        const Divider(),
        for (final source in sources.values) ...[
          Text(texts.sourceIs(source.name), style: bold),
          if (source.license.isNotEmpty) Text(texts.license(source.license)),
          FreshnessNote(source.code),
          SourceLink(source.url),
        ],
      ],
    );
  }
}

class _StudyRow extends StatelessWidget {
  const _StudyRow(this.study);

  final CareerRole study;

  @override
  Widget build(BuildContext context) {
    final details = [
      if (study.title.isNotEmpty) sentence(study.title),
      if (study.body.isNotEmpty) study.body,
      ?formatStudyDates(study.from, study.to),
    ];
    return ListRow(
      label: study.organization.isEmpty
          ? texts.schoolUnknown
          : sentence(study.organization),
      detail: details.isEmpty ? null : details.join(' · '),
    );
  }
}

class _RoleRow extends StatelessWidget {
  const _RoleRow(this.role);

  final CareerRole role;

  @override
  Widget build(BuildContext context) {
    final CareerRole(
      :title,
      :organization,
      :body,
      :constituency,
      :constituencyNumber,
    ) = role;
    return ListRow(
      label: switch (title) {
        '' when role.role == 'member' => texts.member,
        '' => texts.officeUnknown,
        _ => title,
      },
      detail: [
        // The part says the name of the whole.
        if (body.isNotEmpty)
          body
        else if (organization.isNotEmpty)
          organization,
        if (constituency.isNotEmpty)
          constituencyNumber.isEmpty
              ? constituency
              : texts.constituency(constituency, constituencyNumber),
        formatSpan(role.from, role.to),
      ].join(' · '),
    );
  }
}

/// In the order of the page.
const _interestKinds = [
  'employment',
  'consulting',
  'leadership',
  'shareholding',
  'volunteering',
  'office',
];

/// Null for a kind that this version does not know.
String? interestLabel(String kind) => switch (kind) {
  'employment' => texts.interestEmployment,
  'consulting' => texts.interestConsulting,
  'leadership' => texts.interestLeadership,
  'shareholding' => texts.interestShareholding,
  'volunteering' => texts.interestVolunteering,
  'office' => texts.interestOffice,
  _ => null,
};

class _DeclarationView extends StatelessWidget {
  const _DeclarationView(this.declaration);

  final Declaration declaration;

  @override
  Widget build(BuildContext context) {
    final Declaration(:interests, :publishedOn) = declaration;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        Text(
          [
            if (declaration.role.isNotEmpty) declaration.role,
            texts.filedOn(formatDay(declaration.filedOn)),
            if (publishedOn != null) texts.publishedOn(formatDay(publishedOn)),
          ].join(' · '),
        ),
        Notice(icon: Icons.info_outline, message: texts.interestsNote),
        if (interests.isEmpty) Text(texts.interestsNone),
        // A kind that this version does not know comes last, and is not hidden.
        for (final kind in {
          ..._interestKinds,
          for (final one in interests) one.kind,
        })
          if (interests.where((one) => one.kind == kind).toList()
              case final some when some.isNotEmpty) ...[
            Text(interestLabel(kind) ?? texts.otherInterests, style: bold),
            for (final interest in some) _interest(interest),
          ],
        const Divider(),
        Text(texts.sourceIs(declaration.publisher), style: bold),
        if (declaration.license.isNotEmpty)
          Text(texts.license(declaration.license)),
        FreshnessNote(declaration.source, topic: 'declarations'),
        SourceLink(declaration.url),
      ],
    );
  }

  Widget _interest(Interest interest) {
    final Interest(:organization, :activity, :starts, :ends) = interest;
    final period = switch ((_month(starts), _month(ends))) {
      ('', '') => '',
      (final start, '') => texts.termSince(start),
      ('', final end) => texts.untilTime(end),
      (final start, final end) =>
        '${texts.termFrom(start)} ${texts.termTo(end)}',
    };
    return ListRow(
      label: organization.isEmpty ? activity : organization,
      detail: [
        if (organization.isNotEmpty && activity.isNotEmpty) activity,
        if (period.isNotEmpty) period,
      ].join(' · '),
    );
  }
}

/// `2022-05` as `05/2022`. Any other precision stays as it is.
String _month(String iso) => switch (iso.split('-')) {
  [final year, final month] => '$month/$year',
  _ => iso,
};

/// A group and, once unfolded, the vote of its members.
class _GroupTile extends StatefulWidget {
  const _GroupTile({
    required this.group,
    required this.votes,
    required this.onPerson,
  });

  final GroupResult group;
  final List<Vote> votes;
  final ValueChanged<Vote> onPerson;

  @override
  State<_GroupTile> createState() => _GroupTileState();
}

class _GroupTileState extends State<_GroupTile> {
  bool _unfolded = false;

  @override
  Widget build(BuildContext context) {
    final _GroupTile(:group, :votes, :onPerson) = widget;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ListRow(
          label: group.name,
          detail: tallyLabel(group.tally),
          leading: votes.isEmpty
              ? null
              : Icon(_unfolded ? Icons.expand_less : Icons.expand_more),
          trailing: group.position.isEmpty ? null : _Position(group.position),
          onTap: votes.isEmpty
              ? null
              : () => setState(() => _unfolded = !_unfolded),
        ),
        if (_unfolded)
          Padding(
            padding: const EdgeInsets.only(left: 16),
            child: Column(
              children: [
                for (final vote in votes)
                  _PersonRow(vote: vote, onTap: () => onPerson(vote)),
              ],
            ),
          ),
      ],
    );
  }
}

class _PersonRow extends StatelessWidget {
  const _PersonRow({required this.vote, required this.onTap});

  final Vote vote;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final notes = [
      if (vote.byProxy) texts.byProxy,
      if (vote.intended.isNotEmpty) _intended(vote.intended),
    ];
    return ListRow(
      label: vote.name,
      detail: notes.isEmpty ? null : notes.join(' · '),
      trailing: _Position(vote.position),
      onTap: onTap,
    );
  }
}

class _SittingView extends StatefulWidget {
  const _SittingView({
    required this.api,
    required this.chamber,
    required this.of,
  });

  final PoliticsApi api;
  final Chamber chamber;
  final Sitting of;

  @override
  State<_SittingView> createState() => _SittingViewState();
}

class _SittingViewState extends State<_SittingView> {
  /// Where each part of the report that is shown starts.
  final _parts = [0];

  @override
  Widget build(BuildContext context) {
    final _SittingView(:api, :chamber, of: sitting) = widget;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (sitting.title.isNotEmpty) Text(sitting.title),
        if (sitting.agenda.isNotEmpty) ...[
          Text(texts.agenda, style: bold),
          for (final item in sitting.agenda) Text('• $item'),
        ],
        if (sitting.hasReport)
          Text(texts.report, style: bold)
        else
          Text(texts.reportNone),
        FreshnessNote(sitting.source, topic: 'debates'),
        if (sitting.hasReport)
          for (final after in _parts)
            PoliticsLoader(
              key: ValueKey(after),
              load: () => api.report(chamber.code, sitting.code, after: after),
              builder: (_, report) => Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 8,
                children: [
                  for (final passage in report.passages) ...[
                    if (passage.speaker.isNotEmpty)
                      Text(passage.speaker, style: bold),
                    Text(passage.content),
                  ],
                  if (report.next case final next? when after == _parts.last)
                    ActionButton(
                      label: texts.readOn,
                      variant: Variant.tonal,
                      onPressed: () => setState(() => _parts.add(next)),
                    ),
                ],
              ),
            ),
      ],
    );
  }
}

/// Neither good nor bad: no vote is better than another.
const voteColours = {
  'for': Color(0xFF1F6FB2),
  'against': Color(0xFFD9722B),
  'abstention': Color(0xFF8A979E),
};

class OutcomeTag extends StatelessWidget {
  const OutcomeTag(this.outcome, {super.key});

  final String outcome;

  @override
  Widget build(BuildContext context) => switch (outcome) {
    'adopted' => Tag(texts.adopted, tone: Tone.success),
    'rejected' => Tag(texts.rejected, tone: Tone.danger),
    _ => Tag(texts.resultUnknown),
  };
}

/// Neutral on purpose: no vote is better than another.
class _Position extends StatelessWidget {
  const _Position(this.position);

  final String position;

  @override
  Widget build(BuildContext context) => Tag(positionLabel(position));
}

String positionLabel(String position) => switch (position) {
  'for' => texts.voteFor,
  'against' => texts.voteAgainst,
  'abstention' => texts.voteAbstention,
  'not_voting' => texts.voteNone,
  _ => position,
};

String _intended(String position) =>
    texts.intended(positionLabel(position).toLowerCase());

String tallyLabel(Tally tally) {
  final counts = [
    if (tally.votesFor case final count?) texts.someFor('$count'),
    if (tally.against case final count?) texts.someAgainst('$count'),
    if (tally.abstentions case final count?) counted(count, texts.abstentions),
  ];
  return counts.isEmpty ? texts.tallyUnknown : counts.join(' · ');
}

String _kind(String kind) => switch (kind) {
  'plenary' => texts.sittingPlenary,
  'committee' => texts.sittingCommittee,
  _ => texts.sittingOther,
};

String _status(String status) => switch (status) {
  'planned' => texts.sittingPlanned,
  'confirmed' => texts.sittingConfirmed,
  'cancelled' => texts.sittingCancelled,
  _ => status,
};
