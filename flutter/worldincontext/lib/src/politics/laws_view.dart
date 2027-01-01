import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../address.dart';
import '../format.dart';
import '../freshness.dart';
import '../icons.dart';
import '../languages.dart';
import '../parts.dart';
import '../sharing.dart';
import 'politics_api.dart';
import 'politics_view.dart';

/// How many laws are listed before all of them are asked.
const _few = 5;

/// The code of the topic of the laws, in what is known of a source.
const _topic = 'laws';

/// The last laws of a territory, and the texts that its chambers examine. Nothing without any.
class LawsSection extends StatelessWidget {
  LawsSection({required this.api, required this.territoryId, required this.day})
    : super(key: ValueKey(('laws', territoryId, day)));

  final PoliticsApi api;
  final String territoryId;
  final DateTime day;

  @override
  Widget build(BuildContext context) => PoliticsLoader(
    load: () => api.laws(territoryId, day: day),
    absent: 'profile_unavailable',
    builder: (context, found) {
      final laws = [for (final law in found.laws) _law(context, law)];
      final moving = [for (final text in found.moving) _moving(context, text)];
      if (laws.isEmpty && moving.isEmpty) return const SizedBox.shrink();
      return Surface(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: [
            if (laws.isNotEmpty)
              ..._list(context, texts.lastLaws, texts.seeLaws, laws),
            if (moving.isNotEmpty)
              ..._list(context, texts.movingTexts, texts.seeTexts, moving),
            ...freshnessNotes([
              for (final law in found.laws) law.source,
              for (final text in found.moving) text.source,
            ], topic: _topic),
          ],
        ),
      );
    },
  );

  List<Widget> _list(
    BuildContext context,
    String title,
    String more,
    List<Widget> rows,
  ) => [
    IconTitle(title, icon: AppIcons.laws),
    ...rows.take(_few),
    if (rows.length > _few)
      ListRow(
        label: more,
        detail: texts.latestOf(rows.length),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => showModal<void>(
          context,
          title: title,
          maxWidth: 720,
          builder: (_) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 8,
            children: rows,
          ),
        ),
      ),
  ];

  Widget _law(BuildContext context, Law law) => ListRow(
    label: sentence(law.title),
    detail: [
      if (law.number.isNotEmpty) _number(law.number),
      texts.signedOn(formatDay(law.enactedOn)),
      if (law.inForceOn case final day?) texts.inForceOn(formatDay(day)),
    ].join(' · '),
    trailing: const Icon(Icons.chevron_right),
    onTap: () => openText(context, api, law.chamber, law.code, day),
  );

  Widget _moving(BuildContext context, MovingText text) => ListRow(
    label: sentence(text.title),
    detail: [
      formatDay(text.movedOn),
      text.step,
      // Often said by the step already.
      if (text.body.isNotEmpty && !text.step.contains(text.body)) text.body,
    ].join(' · '),
    trailing: const Icon(Icons.chevron_right),
    onTap: () => openText(context, api, text.chamber, text.code, day),
  );
}

/// Opens what is known of a text.
void openText(
  BuildContext context,
  PoliticsApi api,
  String chamber,
  String code,
  DateTime day,
) => showModal<void>(
  context,
  name: WindowAddress.text(chamber, code),
  title: texts.lawText,
  maxWidth: 720,
  headerActions: const [ShareButton(iconOnly: true)],
  builder: (_) => PoliticsLoader(
    load: () => api.text(chamber, code),
    builder: (_, text) => TextView(api: api, text: text, day: day),
  ),
);

/// What a text does, how it was made, and the ballots about it.
class TextView extends StatelessWidget {
  const TextView({
    super.key,
    required this.api,
    required this.text,
    required this.day,
  });

  final PoliticsApi api;
  final LawText text;
  final DateTime day;

  @override
  Widget build(BuildContext context) {
    final applies = text.steps.any((step) => step.kind == 'in_force');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Text(sentence(text.title), style: bold),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            if (_status(text.status) case final status?)
              Tag(status, tone: _tone(text.status)),
            if (text.number.isNotEmpty) Tag(_number(text.number)),
            if (text.kind.isNotEmpty) Tag(text.kind),
          ],
        ),
        if (text.summary.isEmpty)
          Text(texts.lawNoSummary)
        else ...[
          Text(texts.lawSummary, style: bold),
          Text(text.summary),
        ],
        if (text.documentUrl.isNotEmpty)
          SourceLink(text.documentUrl, label: texts.readText),
        if (text.status == 'enacted' && !applies)
          Notice(icon: Icons.info_outline, message: texts.lawNoDate),
        if (text.steps.isNotEmpty) Text(texts.lawSteps, style: bold),
        for (final step in text.steps) _StepRow(step, after: day),
        if (text.ballots.isNotEmpty)
          Text(texts.lawBallots(text.ballots.length), style: bold),
        for (final ballot in text.ballots)
          ListRow(
            label: ballot.title,
            detail: [
              formatDay(ballot.heldOn),
              ballot.chamberName,
              tallyLabel(ballot.tally),
            ].join(' · '),
            trailing: OutcomeTag(ballot.outcome),
            onTap: () =>
                openBallot(context, api, ballot.id, day, number: ballot.number),
          ),
        Text(
          [
            '${texts.sourceIs(text.publisher)}.',
            if (text.license.isNotEmpty) texts.license(text.license),
          ].join(' '),
        ),
        FreshnessNote(text.source, topic: _topic),
        for (final page in text.pages)
          SourceLink(page.url, label: texts.pageOf(page.chamberName)),
      ],
    );
  }
}

class _StepRow extends StatelessWidget {
  const _StepRow(this.step, {required this.after});

  final TextStep step;

  /// The day consulted: what came later is said to be so.
  final DateTime after;

  @override
  Widget build(BuildContext context) {
    final about = [
      if (step.body.isNotEmpty && !step.title.contains(step.body)) step.body,
      if (step.stage.isNotEmpty) step.stage,
      if (step.happenedOn.isAfter(after)) texts.afterShownDay,
    ].join(' · ');
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 12,
      children: [
        ExcludeSemantics(child: Icon(_icon(step.kind), size: 20)),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 2,
            children: [
              Text(formatDay(step.happenedOn), style: mutedStyle(context)),
              Text(step.title),
              if (about.isNotEmpty) Text(about, style: mutedStyle(context)),
              if (step.detail.isNotEmpty) Text(step.detail),
              if (step.url.isNotEmpty) SourceLink(step.url),
            ],
          ),
        ),
      ],
    );
  }
}

/// Some countries give a number, others a name such as `Public Law 119-27`.
String _number(String number) =>
    number.startsWith(RegExp('[0-9]')) ? texts.lawNumber(number) : number;

IconData _icon(String kind) => switch (kind) {
  'introduced' => Icons.note_add_outlined,
  'committee' => Icons.groups_outlined,
  'adopted' => Icons.check_circle_outline,
  'rejected' || 'vetoed' => Icons.cancel_outlined,
  'withdrawn' => Icons.undo,
  'review' => Icons.balance,
  'enacted' => Icons.draw_outlined,
  'published' => Icons.article_outlined,
  'in_force' => Icons.event_available,
  _ => Icons.circle_outlined,
};

/// Null if the source does not say, or for one published since this version.
String? _status(String status) => switch (status) {
  'pending' => texts.lawPending,
  'enacted' => texts.law,
  'adopted' => texts.adopted,
  'rejected' => texts.rejected,
  'withdrawn' => texts.withdrawn,
  'lapsed' => texts.lapsed,
  _ => null,
};

Tone _tone(String status) => switch (status) {
  'enacted' || 'adopted' => Tone.success,
  'rejected' => Tone.danger,
  _ => Tone.neutral,
};
