import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../format.dart';
import 'heritage_api.dart';
import 'heritage_controller.dart';
import '../icons.dart';
import '../parts.dart';
import '../languages.dart';
import '../links_api.dart';
import '../ties.dart';

/// The site that is open, or the list of those of the day.
class HeritagePanel extends StatelessWidget {
  const HeritagePanel({
    super.key,
    required this.heritage,
    required this.ties,
    required this.onDay,
  });

  final HeritageController heritage;
  final Ties ties;

  /// Changes the day of the whole screen.
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => switch (heritage.open) {
    // The key starts each site at the top.
    final site? => _SitePanel(
      key: ValueKey(site.id),
      heritage: heritage,
      ties: ties,
      site: site,
    ),
    null => _ListPanel(heritage: heritage, onDay: onDay),
  };
}

class _ListPanel extends StatelessWidget {
  const _ListPanel({required this.heritage, required this.onDay});

  final HeritageController heritage;
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) {
    final kind = heritage.kind;
    return Panel(
      title: texts.titleOn(
        kind?.name ?? texts.heritage,
        formatDay(heritage.day),
      ),
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (kind != null && kind.description.isNotEmpty)
            Text(kind.description),
          if (heritage.sites.error case final error?)
            Failure(error: error, onRetry: heritage.retry)
          else if (heritage.sites.value case final found?)
            ..._found(found, kind)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _found(HeritageSites found, HeritageKind? kind) {
    if (kind == null) return [Empty(texts.heritageUnpublished)];
    if (found.sites.isEmpty) {
      final first = kind.firstDay;
      return [
        Empty(texts.heritageNone),
        if (first != null && heritage.day.isBefore(first))
          Align(
            alignment: Alignment.centerLeft,
            child: ActionButton(
              label: texts.goToYear(first.year + 1),
              size: ControlSize.small,
              variant: Variant.outlined,
              // In its first year, a site is often only possibly there.
              onPressed: () => onDay(DateTime.utc(first.year + 1)),
            ),
          ),
      ];
    }
    return [
      Text(counted(found.sites.length, texts.heritageCount), style: bold),
      SearchList(
        controller: heritage,
        items: found.sites,
        textOf: (site) => '${site.name} ${site.location}',
        row: (site) => ListRow(
          label: site.name,
          detail: [
            if (site.nature.isNotEmpty) site.nature,
            if (site.location.isNotEmpty) site.location,
            if (!site.certain) texts.uncertainDate,
            if (site.point == null) texts.noMark,
          ].join(' · '),
          leading: const Icon(AppIcons.heritage),
          onTap: () => heritage.openSite(site),
        ),
        label: texts.heritageFind,
        empty: texts.heritageNobody,
        cut: (count) =>
            texts.heritageCut(SearchList.most, formatNumber('$count')),
      ),
      for (final source in found.sources) SourceCard(source),
    ];
  }
}

class _SitePanel extends StatelessWidget {
  const _SitePanel({
    super.key,
    required this.heritage,
    required this.ties,
    required this.site,
  });

  final HeritageController heritage;
  final Ties ties;
  final HeritageSite site;

  @override
  Widget build(BuildContext context) {
    final detail = heritage.detail;
    return Panel(
      title: site.name,
      scrollable: true,
      actions: [
        IconAction(Icons.close, texts.backToList, onPressed: heritage.close),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (site.nature.isNotEmpty) Text(site.nature),
          if (site.location.isNotEmpty) Text(texts.placeToday(site.location)),
          if (detail.error case final error?)
            Failure(error: error, onRetry: heritage.retry)
          else if (detail.value case final known?) ...[
            _DatesCard(known),
            if (known.protections.isNotEmpty) _ProtectionsCard(known),
            if (known.linksKey.isNotEmpty)
              TiesSection(ties: ties, party: Party.monument(known.linksKey)),
            if (known.url.isNotEmpty)
              Align(
                alignment: Alignment.centerLeft,
                child: SourceLink(known.url, label: texts.seeItsPage),
              ),
          ] else
            const Waiting(),
          for (final source
              in heritage.sites.value?.sources ?? const <Source>[])
            SourceCard(source),
        ],
      ),
    );
  }
}

class _DatesCard extends StatelessWidget {
  const _DatesCard(this.known);

  final SiteDetail known;

  @override
  Widget build(BuildContext context) {
    final end = known.period.to.earliest?.year;
    final before = !known.startsWhenBuilt && known.built.isEmpty;
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 6,
        children: [
          Text(
            before
                ? texts.builtUnknown
                : texts.builtOn(formatWrittenDate(known.built)),
            style: bold,
          ),
          if (!known.startsWhenBuilt) Text(texts.shownFromProtection),
          if (end != null)
            Text(
              known.startsWhenBuilt
                  ? texts.goneIn(end)
                  : texts.unlistedSince(end),
            ),
          if (!known.period.certain)
            Tag(texts.uncertainThatDay, tone: Tone.warning),
        ],
      ),
    );
  }
}

class _ProtectionsCard extends StatelessWidget {
  const _ProtectionsCard(this.known);

  final SiteDetail known;

  @override
  Widget build(BuildContext context) => Surface(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 6,
      children: [
        Text(texts.protections, style: bold),
        for (final (:name, :since) in known.protections)
          Text(
            since.isEmpty
                ? texts.protectionUndated(sentence(name))
                : texts.protectionSince(
                    sentence(name),
                    formatWrittenDate(since),
                  ),
          ),
      ],
    ),
  );
}
