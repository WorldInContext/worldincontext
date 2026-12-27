import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
import 'world_controller.dart';

/// Who was in charge that day. Nothing at all when no source knows.
List<Widget> governmentSection(
  Loaded<Government> government, {
  required VoidCallback onRetry,
}) {
  if (government.error case ApiException()) {
    return [
      Notice(
        icon: Icons.error_outline,
        tone: Tone.danger,
        title: 'Dirigeants non chargés',
        message: 'La liste des dirigeants n’a pas pu être lue.',
        action: ActionButton(
          label: 'Réessayer',
          variant: Variant.outlined,
          tone: Tone.danger,
          size: ControlSize.small,
          onPressed: onRetry,
        ),
      ),
    ];
  }
  final offices = government.value?.offices ?? const [];
  if (offices.isEmpty) return const [];
  return [
    for (final office in offices)
      _OfficeCard(office, key: ValueKey(office.role)),
  ];
}

class _OfficeCard extends StatefulWidget {
  const _OfficeCard(this.office, {super.key});

  final Office office;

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
    final muted = ThemeTokens.of(context).palette.mutedText;
    final sources = {
      for (final holder in holders)
        for (final Term(:source) in holder.terms) source.name: source,
    }.values;
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(name, style: const TextStyle(fontWeight: FontWeight.w700)),
          if (!isShared && holders.length > 1)
            const Notice(
              icon: Icons.info_outline,
              message:
                  'Plusieurs personnes sont possibles à cette date : les sources '
                  'diffèrent, ou la date du changement n’est pas connue au jour près.',
            ),
          for (final holder in shown) _HolderRow(holder),
          if (holders.length > _few)
            ActionButton(
              label: _all ? 'Réduire' : 'Afficher les ${holders.length}',
              variant: Variant.plain,
              size: ControlSize.small,
              onPressed: () => setState(() => _all = !_all),
            ),
          Text(
            '${sources.length > 1 ? 'Sources' : 'Source'} : '
            '${[for (final source in sources) '${source.name} (${authorityLabel(source.authority).toLowerCase()})'].join(' ; ')}',
            style: TextStyle(fontSize: 12, color: muted),
          ),
        ],
      ),
    );
  }
}

class _HolderRow extends StatelessWidget {
  const _HolderRow(this.holder);

  final Holder holder;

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
    final link = Uri.tryParse(
      reference.evidence.isEmpty ? reference.source.url : reference.evidence,
    );
    // The address comes from data: only open web pages.
    final opens =
        link != null && (link.isScheme('https') || link.isScheme('http'));
    return ListRow(
      label: holder.name,
      detail: [
        ...titles,
        formatTerm(reference.period),
        if (!certain) 'date incertaine',
      ].join(' · '),
      trailing: opens ? const Icon(Icons.open_in_new, size: 16) : null,
      onTap: opens ? () => launchUrl(link) : null,
    );
  }
}
