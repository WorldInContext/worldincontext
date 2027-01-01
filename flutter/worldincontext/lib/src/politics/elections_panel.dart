import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'elections_api.dart';
import 'elections_controller.dart';
import '../format.dart';
import '../icons.dart';
import '../loaded.dart';
import '../parts.dart';
import '../world_controller.dart';
import '../languages.dart';

/// The election of the map: its result in the territory that is open, or in the whole one.
class ElectionsPanel extends StatefulWidget {
  const ElectionsPanel({super.key, required this.world});

  final WorldController world;

  @override
  State<ElectionsPanel> createState() => _ElectionsPanelState();
}

class _ElectionsPanelState extends State<ElectionsPanel> {
  static const _step = 12;

  /// The others are shown little by little.
  int _rows = _step;

  /// An election can have 38 lists. This one shows them all.
  String? _whole;
  static const _choices = 8;

  @override
  Widget build(BuildContext context) {
    final world = widget.world;
    final elections = world.elections;
    final open = world.openId != null;
    return Panel(
      title: open
          ? formatNames(world.openNames)
          : world.inside != null
          ? formatNames(world.inside!.names)
          : texts.titleOn(texts.elections, formatDay(world.day)),
      scrollable: true,
      actions: [
        if (open)
          IconAction(Icons.close, texts.leaveTerritory, onPressed: world.close)
        else if (world.inside != null)
          IconAction(
            Icons.arrow_back,
            texts.previousMap,
            onPressed: world.leave,
          ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (world.error case final error?)
            Failure(error: error, onRetry: world.retry)
          else if (elections.all.error case final error?)
            Failure(error: error, onRetry: elections.retry)
          else if (elections.all.value case final all?
              when elections.day != null)
            ..._found(all, elections)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _found(Elections all, ElectionsController elections) {
    final world = widget.world;
    if (all.elections.isEmpty) {
      return [Empty(texts.electionsUnpublished)];
    }
    final election = elections.election;
    final others = elections.listed
        .where((one) => !one.heldOn.isAfter(world.today))
        .toList();
    return [
      if (election == null)
        Empty(texts.electionsNone)
      else ...[
        Text(
          electionTitle(election.name, election.round),
          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
        ),
        Text(formatDay(election.heldOn)),
        if (election.question.isNotEmpty)
          Text(
            texts.quoted(election.question),
            style: const TextStyle(fontStyle: FontStyle.italic),
          ),
        for (final division in world.openDivisions)
          ListRow(
            label: division.name,
            detail: texts.seeOnMap,
            leading: const Icon(Icons.account_tree_outlined),
            trailing: Tag(formatNumber('${division.territories}')),
            onTap: () => world.enter(division),
          ),
        ..._result(elections),
        if (election.note.isNotEmpty)
          Notice(icon: Icons.info_outline, message: election.note),
        if (all.sourceOf(election) case final source?) SourceCard(source),
      ],
      const Divider(),
      Text(texts.allElections, style: bold),
      Column(
        children: [
          for (final one in others.take(_rows))
            ListRow(
              label: electionTitle(one.name, one.round),
              detail: formatDay(one.heldOn),
              selected: one.code == election?.code,
              onTap: () => world.openElection(one.code, one.heldOn),
            ),
        ],
      ),
      if (others.length > _rows)
        ActionButton(
          label: texts.showMore,
          variant: Variant.outlined,
          onPressed: () => setState(() => _rows += _step),
        ),
    ];
  }

  List<Widget> _result(ElectionsController elections) {
    final Loaded(:value, :error) = elections.result;
    if (error case ApiErrorResponse(code: 'result_not_found')) {
      return [Empty(texts.electionNoResult)];
    }
    if (error != null) {
      return [Failure(error: error, onRetry: elections.retry)];
    }
    if (value == null) {
      return [if (elections.result.loading) const Waiting()];
    }
    final colours = elections.colours;
    // A button for one line would take more room than the line.
    final shown =
        _whole == elections.election?.code || value.votes.length <= _choices + 1
        ? value.votes.length
        : _choices;
    final ElectionResult(:registered, :voters, :expressed) = value;
    // Each voter has several votes in some elections: they are not a share of the voters.
    final several = voters != null && expressed != null && expressed > voters;
    // The source can count the blank votes with the spoiled ones.
    final unused = voters == null || expressed == null || several
        ? null
        : voters - expressed;
    return [
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 10,
        children: [
          for (final one in value.votes.take(shown))
            _Choice(one, colour: colours[one.code], expressed: expressed),
          if (value.votes.length > shown)
            ActionButton(
              label: texts.seeOthers(value.votes.length - shown),
              variant: Variant.outlined,
              onPressed: () =>
                  setState(() => _whole = elections.election?.code),
            ),
        ],
      ),
      Column(
        children: [
          for (final (label, count, whole) in [
            (texts.registered, registered, null),
            (texts.voters, voters, registered),
            if (value.blank != null && value.spoiled != null) ...[
              (texts.blankVotes, value.blank, voters),
              (texts.spoiledVotes, value.spoiled, voters),
            ] else
              (texts.blankAndSpoiled, unused, voters),
            (
              several ? texts.votes : texts.validVotes,
              expressed,
              several ? null : voters,
            ),
          ])
            if (count != null) _Line(label, count, whole),
        ],
      ),
      if (value.votes.length > 2)
        Notice(icon: Icons.info_outline, message: texts.aheadIsNotElected),
    ];
  }
}

class _Choice extends StatelessWidget {
  const _Choice(this.votes, {required this.colour, required this.expressed});

  final Votes votes;
  final Color? colour;
  final int? expressed;

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    final share = shareOf(votes.votes, expressed);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 4,
      children: [
        Row(
          spacing: 8,
          children: [
            Expanded(
              child: Text(
                votes.name,
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
            if (share != null) Text(formatVoteShare(share), style: bold),
          ],
        ),
        if (share != null)
          ExcludeSemantics(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: SizedBox(
                height: 8,
                child: ColoredBox(
                  color: palette.mutedText.withValues(alpha: 0.18),
                  child: FractionallySizedBox(
                    alignment: Alignment.centerLeft,
                    widthFactor: share.clamp(0, 1),
                    child: ColoredBox(color: colour ?? palette.mutedText),
                  ),
                ),
              ),
            ),
          ),
        Text(
          [
            // The votes are sometimes given by party.
            if (votes.affiliation != votes.name) ?votes.affiliation,
            counted(votes.votes, texts.votesCount),
          ].join(' · '),
          style: mutedStyle(context),
        ),
      ],
    );
  }
}

class _Line extends StatelessWidget {
  const _Line(this.label, this.count, this.whole);

  final String label;
  final int count;

  /// What [count] is a part of.
  final int? whole;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 2),
    child: Row(
      spacing: 8,
      children: [
        Expanded(child: Text(label)),
        Text(formatNumber('$count')),
        SizedBox(
          width: 64,
          child: Text(switch (shareOf(count, whole)) {
            null => '',
            final share => formatVoteShare(share),
          }, textAlign: TextAlign.end),
        ),
      ],
    ),
  );
}

/// The last elections of a territory, in its profile. Empty if none is known.
class ElectionsSection extends StatelessWidget {
  const ElectionsSection({super.key, required this.world});

  final WorldController world;

  static const _rows = 3;

  @override
  Widget build(BuildContext context) {
    final Loaded(:value, :error) = world.past;
    if (error != null) return Failure(error: error, onRetry: world.retry);
    if (value == null || value.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          texts.lastElections,
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
        ),
        for (final one in value.take(_rows))
          ListRow(
            label: electionTitle(one.name, one.round),
            detail: [
              formatDay(one.heldOn),
              ?_first(one.summary),
              if (shareOf(one.summary.voters, one.summary.registered)
                  case final share?)
                texts.turnout(formatVoteShare(share)),
            ].join(' · '),
            leading: const Icon(AppIcons.elections),
            onTap: () => world.openElection(one.election, one.heldOn),
          ),
      ],
    );
  }

  String? _first(Summary summary) {
    final names = summary.leading.map((one) => one.name).join(texts.namesAnd);
    if (names.isEmpty) return null;
    if (summary.leading.length > 1) return texts.tied(names);
    final share = shareOf(summary.leading.first.votes, summary.expressed);
    return share == null
        ? texts.ahead(names)
        : texts.aheadWith(names, formatVoteShare(share));
  }
}
