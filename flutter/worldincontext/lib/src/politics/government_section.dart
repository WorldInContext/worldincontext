import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api.dart';
import '../format.dart';
import '../freshness.dart';
import '../loaded.dart';
import '../parts.dart';
import 'politics_api.dart';
import 'politics_view.dart';
import '../languages.dart';

/// Who was in charge that day. Nothing at all when no source knows.
List<Widget> governmentSection(
  Loaded<Government> government, {
  required PoliticsApi api,
  required DateTime day,
  required VoidCallback onRetry,
}) {
  if (government.error case ApiException()) {
    return [
      RetryNotice(
        title: texts.leadersFailedTitle,
        message: texts.leadersFailed,
        onRetry: onRetry,
      ),
    ];
  }
  final offices = government.value?.offices ?? const [];
  if (offices.isEmpty) return const [];
  return [
    for (final office in offices)
      _OfficeCard(office, api: api, day: day, key: ValueKey(office.role)),
  ];
}

class _OfficeCard extends StatefulWidget {
  const _OfficeCard(
    this.office, {
    super.key,
    required this.api,
    required this.day,
  });

  final Office office;
  final PoliticsApi api;
  final DateTime day;

  @override
  State<_OfficeCard> createState() => _OfficeCardState();
}

class _OfficeCardState extends State<_OfficeCard> {
  /// Holders shown before the button, since a government can have sixty members.
  static const _few = 5;

  bool _all = false;

  @override
  Widget build(BuildContext context) {
    final Office(:name, :holders, :isShared) = widget.office;
    final shown = _all ? holders : holders.take(_few).toList();
    final sources = {
      for (final holder in holders)
        for (final Term(:source) in holder.terms) source.name: source,
    }.values;
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(name, style: bold),
          if (!isShared && holders.length > 1)
            Notice(icon: Icons.info_outline, message: texts.leadersSeveral),
          for (final holder in shown)
            _HolderRow(holder, api: widget.api, day: widget.day),
          if (holders.length > _few)
            ActionButton(
              label: _all ? texts.showLess : texts.showAll(holders.length),
              variant: Variant.plain,
              size: ControlSize.small,
              onPressed: () => setState(() => _all = !_all),
            ),
          Text(
            texts.sourcesAre(
              sources.length,
              [
                for (final source in sources)
                  '${source.name} (${authorityLabel(source.authority).toLowerCase()})',
              ].join(texts.semicolon),
            ),
            style: mutedStyle(context),
          ),
          ...freshnessNotes([for (final source in sources) source.code]),
        ],
      ),
    );
  }
}

class _HolderRow extends StatelessWidget {
  const _HolderRow(this.holder, {required this.api, required this.day});

  final Holder holder;
  final PoliticsApi api;
  final DateTime day;

  @override
  Widget build(BuildContext context) {
    // The most trusted source comes first: its words, and its dates.
    final reference = holder.terms.first;
    final titles = {
      for (final term in holder.terms)
        if (term.source.name == reference.source.name && term.title.isNotEmpty)
          term.title,
    };
    final certain = holder.terms.any((term) => term.period.certain);
    final page = reference.evidence.isEmpty
        ? reference.source.url
        : reference.evidence;
    final link = webPage(page);
    return ListRow(
      label: holder.name,
      detail: [
        ...titles,
        formatTerm(reference.period),
        if (!certain) texts.uncertainDate,
      ].join(' · '),
      trailing: switch (holder.career) {
        _? => const Icon(Icons.chevron_right),
        null when link != null => const Icon(Icons.open_in_new, size: 16),
        null => null,
      },
      onTap: switch (holder.career) {
        final person? => () => _open(context, person, reference.source, page),
        null when link != null => () => launchUrl(link),
        null => null,
      },
    );
  }

  /// The page of the person, then the source that the line opens for the others.
  void _open(BuildContext context, Person person, Source source, String page) =>
      openPerson(
        context,
        api,
        person,
        day,
        more: [
          const Divider(),
          Text(texts.officeSource(source.name), style: bold),
          FreshnessNote(source.code),
          SourceLink(page),
        ],
      );
}
