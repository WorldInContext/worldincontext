import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'format.dart';
import 'links_api.dart';
import 'links_controller.dart';
import 'parts.dart';

/// What ties the territory that is open to the others, and to its media. Nothing at all when nothing is known.
class LinksSection extends StatelessWidget {
  const LinksSection({super.key, required this.links, required this.onOpen});

  final LinksController links;

  /// Opens the territory with this key, or null if it is not on the map.
  final VoidCallback? Function(String key) onOpen;

  @override
  Widget build(BuildContext context) {
    final party = links.party;
    final shown = party == null ? links.links : links.members;
    if (shown.error != null) {
      return Notice(
        icon: Icons.error_outline,
        tone: Tone.danger,
        title: 'Liens non chargés',
        message: 'Les liens avec les autres pays n’ont pas pu être lus.',
        action: ActionButton(
          label: 'Réessayer',
          variant: Variant.outlined,
          tone: Tone.danger,
          size: ControlSize.small,
          onPressed: links.retry,
        ),
      );
    }
    final found = shown.value;
    if (party == null && (found == null || found.groups.isEmpty)) {
      return const SizedBox.shrink();
    }
    var theme = '';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        if (party == null)
          const Text(
            'Liens de ce pays',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
          )
        else ...[
          Text(
            sentence(party.name),
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
          ),
          ActionButton(
            label: links.previous == null
                ? 'Revenir aux liens du pays'
                : 'Revenir à ${links.previous!.name}',
            icon: Icons.arrow_back,
            variant: Variant.outlined,
            size: ControlSize.small,
            onPressed: links.leaveParty,
          ),
        ],
        if (found == null)
          const Waiting()
        else if (found.groups.isEmpty)
          const Empty('Aucun lien connu à cette date.'),
        for (final group in found?.groups ?? const <LinkGroup>[]) ...[
          if (party == null && group.theme.isNotEmpty && group.theme != theme)
            Text(
              theme = group.theme,
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
          _GroupCard(
            group,
            key: ValueKey((party?.key, group.id)),
            source: found!.sources[group.source],
            drawn: links.drawn?.id == group.id,
            onDraw: () => links.toggle(group),
            onPartner: (partner) => partner.isTerritory
                ? onOpen(partner.key)
                : () => links.openParty(partner),
          ),
        ],
        // Said once, even if a source has several kinds of links.
        for (final code in {
          for (final group in found?.groups ?? const <LinkGroup>[])
            group.source,
        })
          if (found!.sources[code] case final source?) _SourceCard(source),
      ],
    );
  }
}

/// Where links come from, and what the reader must know to understand them.
class _SourceCard extends StatelessWidget {
  const _SourceCard(this.source);

  final LinkSource source;

  @override
  Widget build(BuildContext context) {
    final small = TextStyle(
      fontSize: 12,
      color: ThemeTokens.of(context).palette.mutedText,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 4,
      children: [
        Text(
          'Source : ${source.name}',
          style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
        ),
        if (source.note.isNotEmpty) Text(source.note, style: small),
        if (source.license.isNotEmpty)
          Text('Licence : ${source.license}', style: small),
        SourceLink(source.url),
      ],
    );
  }
}

class _GroupCard extends StatefulWidget {
  const _GroupCard(
    this.group, {
    super.key,
    required this.source,
    required this.drawn,
    required this.onDraw,
    required this.onPartner,
  });

  final LinkGroup group;
  final LinkSource? source;
  final bool drawn;
  final VoidCallback onDraw;
  final VoidCallback? Function(Party partner) onPartner;

  @override
  State<_GroupCard> createState() => _GroupCardState();
}

class _GroupCardState extends State<_GroupCard> {
  /// Partners shown before the button.
  static const _few = 5;

  bool _all = false;

  @override
  Widget build(BuildContext context) {
    final LinkGroup(:name, :links, :total, :period, :unit, :description) =
        widget.group;
    final muted = ThemeTokens.of(context).palette.mutedText;
    final small = TextStyle(fontSize: 12, color: muted);
    final source = widget.source;
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(name, style: const TextStyle(fontWeight: FontWeight.w700)),
          if (total != null)
            Text(
              '${formatLinkValue(total, unit)} · ${formatPeriod(period!)}',
              style: const TextStyle(fontSize: 16),
            ),
          if (description.isNotEmpty) Text(description, style: small),
          for (final link in _all ? links : links.take(_few))
            _LinkRow(
              link,
              unit: unit,
              total: total,
              onTap: widget.onPartner(link.partner),
            ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              if (links.length > _few)
                ActionButton(
                  label: _all ? 'Réduire' : 'Afficher les ${links.length}',
                  variant: Variant.plain,
                  size: ControlSize.small,
                  onPressed: () => setState(() => _all = !_all),
                ),
              if (links.any((link) => link.partner.isTerritory))
                ActionButton(
                  label: widget.drawn
                      ? 'Retirer de la carte'
                      : 'Voir sur la carte',
                  icon: widget.drawn ? Icons.layers_clear : Icons.public,
                  variant: widget.drawn ? Variant.filled : Variant.tonal,
                  size: ControlSize.small,
                  onPressed: widget.onDraw,
                ),
            ],
          ),
          if (source != null)
            Text('Source : ${source.publisher}', style: small),
        ],
      ),
    );
  }
}

class _LinkRow extends StatelessWidget {
  const _LinkRow(
    this.link, {
    required this.unit,
    required this.total,
    required this.onTap,
  });

  final Link link;
  final String unit;
  final int? total;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final Link(:partner, :title, :value, :period) = link;
    final details = [
      if (title.isNotEmpty) title,
      if (period != null) formatMembership(period),
      if (value != null && total != null && total! > 0 && value > 0)
        formatShare(value / total!),
    ];
    return ListRow(
      label: sentence(partner.name),
      detail: details.isEmpty ? null : details.join(' · '),
      trailing: value != null
          ? Text(
              formatLinkValue(value, unit),
              style: const TextStyle(fontWeight: FontWeight.w600),
            )
          : onTap == null
          ? null
          : const Icon(Icons.chevron_right),
      onTap: onTap,
    );
  }
}
