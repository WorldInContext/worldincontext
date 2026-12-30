import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../format.dart';
import 'heritage_api.dart';
import 'heritage_controller.dart';
import '../icons.dart';
import '../parts.dart';

/// The site that is open, or the list of those of the day.
class HeritagePanel extends StatelessWidget {
  const HeritagePanel({super.key, required this.heritage, required this.onDay});

  final HeritageController heritage;

  /// Changes the day of the whole screen.
  final ValueChanged<DateTime> onDay;

  @override
  Widget build(BuildContext context) => switch (heritage.open) {
    // The key starts each site at the top.
    final site? => _SitePanel(
      key: ValueKey(site.id),
      heritage: heritage,
      site: site,
    ),
    null => _ListPanel(heritage: heritage, onDay: onDay),
  };
}

class _ListPanel extends StatefulWidget {
  const _ListPanel({required this.heritage, required this.onDay});

  final HeritageController heritage;
  final ValueChanged<DateTime> onDay;

  @override
  State<_ListPanel> createState() => _ListPanelState();
}

class _ListPanelState extends State<_ListPanel> {
  /// There can be thousands of sites: beyond this, the user looks for one by its name.
  static const _rows = 100;

  String _search = '';

  @override
  Widget build(BuildContext context) {
    final heritage = widget.heritage;
    final kind = heritage.kind;
    return Panel(
      title: 'Patrimoine au ${formatDay(heritage.day)}',
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (heritage.kinds.length > 1)
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final one in heritage.kinds)
                  ShownButton(
                    label: one.name,
                    shown: one.code == kind?.code,
                    onPressed: () => heritage.choose(one),
                  ),
              ],
            ),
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
    if (kind == null) return const [Empty('Aucun site n’est publié.')];
    if (found.sites.isEmpty) {
      final first = kind.firstDay;
      return [
        const Empty('Aucun site connu à cette date.'),
        if (first != null && widget.heritage.day.isBefore(first))
          Align(
            alignment: Alignment.centerLeft,
            child: ActionButton(
              label: 'Aller en ${first.year + 1}',
              size: ControlSize.small,
              variant: Variant.outlined,
              // In its first year, a site is often only possibly there.
              onPressed: () => widget.onDay(DateTime.utc(first.year + 1)),
            ),
          ),
      ];
    }
    final search = foldText(_search.trim());
    final sites = [
      for (final site in found.sites)
        if (foldText('${site.name} ${site.location}').contains(search)) site,
    ];
    return [
      Text(
        formatCount(found.sites.length, 'site connu', 'sites connus'),
        style: const TextStyle(fontWeight: FontWeight.w700),
      ),
      if (found.sites.length > _rows)
        InputField(
          label: 'Trouver un nom, une ville ou un pays',
          value: _search,
          onChanged: (text) => setState(() => _search = text ?? ''),
        ),
      if (sites.isEmpty)
        const Empty('Aucun site de ce nom ou de ce lieu.')
      else
        Column(
          children: [
            for (final site in sites.take(_rows))
              ListRow(
                label: site.name,
                detail: [
                  if (site.nature.isNotEmpty) site.nature,
                  if (site.location.isNotEmpty) site.location,
                  if (!site.certain) 'date incertaine',
                  if (site.point == null) 'pas de repère sur la carte',
                ].join(' · '),
                leading: const Icon(AppIcons.heritage),
                onTap: () => widget.heritage.openSite(site),
              ),
          ],
        ),
      if (sites.length > _rows)
        Text(
          '$_rows sites affichés sur ${formatNumber('${sites.length}')}, '
          'les plus connus.',
        ),
      for (final source in found.sources) NotedSourceCard(source),
    ];
  }
}

class _SitePanel extends StatelessWidget {
  const _SitePanel({super.key, required this.heritage, required this.site});

  final HeritageController heritage;
  final HeritageSite site;

  @override
  Widget build(BuildContext context) {
    final detail = heritage.detail;
    return Panel(
      title: site.name,
      scrollable: true,
      actions: [
        ActionButton(
          label: 'Revenir à la liste',
          icon: Icons.close,
          iconOnly: true,
          variant: Variant.plain,
          tone: Tone.neutral,
          onPressed: heritage.close,
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (site.nature.isNotEmpty) Text(site.nature),
          if (site.location.isNotEmpty)
            Text('Lieu, d’après les noms d’aujourd’hui : ${site.location}'),
          if (detail.error case final error?)
            Failure(error: error, onRetry: heritage.retry)
          else if (detail.value case final known?) ...[
            _DatesCard(known),
            if (known.protections.isNotEmpty) _ProtectionsCard(known),
            if (known.url.isNotEmpty)
              Align(
                alignment: Alignment.centerLeft,
                child: SourceLink(known.url, label: 'Voir sa page'),
              ),
          ] else
            const Waiting(),
          for (final source
              in heritage.sites.value?.sources ?? const <EventSource>[])
            NotedSourceCard(source),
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
                ? 'Date de construction ou d’origine inconnue'
                : 'Construction ou origine : ${known.built}',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          if (!known.startsWhenBuilt)
            const Text(
              'La carte le montre à partir de sa protection. Il existait déjà avant.',
            ),
          if (end != null)
            Text(
              known.startsWhenBuilt
                  ? 'Disparu : $end'
                  : 'N’est plus sur la liste, ou plus sous cette forme, depuis $end',
            ),
          if (!known.period.certain)
            const Tag('Date incertaine ce jour-là', tone: Tone.warning),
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
        const Text(
          'Protections actuelles',
          style: TextStyle(fontWeight: FontWeight.w700),
        ),
        for (final (:name, :since) in known.protections)
          Text(
            since.isEmpty
                ? '${sentence(name)}, date inconnue'
                : '${sentence(name)}, depuis $since',
          ),
      ],
    ),
  );
}
