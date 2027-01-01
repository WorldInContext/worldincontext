import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'format.dart';
import 'freshness.dart';
import 'icons.dart';
import 'api.dart' show Source;
import 'links_api.dart';
import 'links_controller.dart';
import 'parts.dart';
import 'languages.dart';

/// What ties the territory that is open to the others, and to its media
/// and fortunes. Nothing at all when nothing is known.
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
      return RetryNotice(
        title: texts.linksFailed,
        message: texts.linksFailedNote,
        onRetry: links.retry,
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
          IconTitle(
            texts.linksOfCountry,
            icon: AppIcons.relations,
            fontSize: 16,
          )
        else ...[
          Text(
            sentence(party.name),
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
          ),
          ActionButton(
            label: links.previous == null
                ? texts.backToLinks
                : texts.backTo(links.previous!.name),
            icon: Icons.arrow_back,
            variant: Variant.outlined,
            size: ControlSize.small,
            onPressed: links.leaveParty,
          ),
          ItemLinks(party.key),
        ],
        if (found == null)
          const Waiting()
        else if (found.groups.isEmpty)
          Empty(texts.linksNone),
        for (final group in found?.groups ?? const <LinkGroup>[]) ...[
          if (party == null && group.theme.isNotEmpty && group.theme != theme)
            IconTitle(theme = group.theme, icon: AppIcons.ofTheme(group.theme)),
          LinkGroupCard(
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

  final Source source;

  @override
  Widget build(BuildContext context) {
    final small = mutedStyle(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 4,
      children: [
        Text(
          texts.sourceIs(source.name),
          style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
        ),
        if (source.note.isNotEmpty) Text(source.note, style: small),
        if (source.license.isNotEmpty)
          Text(texts.license(source.license), style: small),
        FreshnessNote(source.code),
        SourceLink(source.url),
      ],
    );
  }
}

/// The links of one kind, with the first partners.
class LinkGroupCard extends StatefulWidget {
  const LinkGroupCard(
    this.group, {
    super.key,
    required this.source,
    this.drawn = false,
    this.onDraw,
    required this.onPartner,
  });

  final LinkGroup group;
  final Source? source;
  final bool drawn;

  /// Shows them on the map. Null if it cannot.
  final VoidCallback? onDraw;
  final VoidCallback? Function(Party partner) onPartner;

  @override
  State<LinkGroupCard> createState() => _LinkGroupCardState();
}

class _LinkGroupCardState extends State<LinkGroupCard> {
  /// Partners shown before the button.
  static const _few = 5;

  bool _all = false;

  @override
  Widget build(BuildContext context) {
    final LinkGroup(:name, :links, :total, :period, :unit, :description) =
        widget.group;
    final small = mutedStyle(context);
    final source = widget.source;
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(name, style: bold),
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
              // The share of a link that is alone says nothing.
              total: links.length > 1 ? total : null,
              onTap: widget.onPartner(link.partner),
            ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              if (links.length > _few)
                ActionButton(
                  label: _all ? texts.showLess : texts.showAll(links.length),
                  variant: Variant.plain,
                  size: ControlSize.small,
                  onPressed: () => setState(() => _all = !_all),
                ),
              if (widget.onDraw != null &&
                  links.any((link) => link.partner.isTerritory))
                ActionButton(
                  label: widget.drawn ? texts.removeFromMap : texts.seeOnMap,
                  icon: widget.drawn ? Icons.layers_clear : Icons.public,
                  variant: widget.drawn ? Variant.filled : Variant.tonal,
                  size: ControlSize.small,
                  onPressed: widget.onDraw,
                ),
            ],
          ),
          if (source != null)
            Text(texts.sourceIs(source.publisher), style: small),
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
      if (period != null)
        value == null ? formatMembership(period) : formatPeriod(period),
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
