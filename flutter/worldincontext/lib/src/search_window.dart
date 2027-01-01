import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'address.dart';
import 'culture/creations_panel.dart';
import 'economy/companies_panel.dart';
import 'api.dart';
import 'format.dart';
import 'icons.dart';
import 'languages.dart';
import 'parts.dart';
import 'politics/politics_api.dart';
import 'politics/politics_view.dart';
import 'search_api.dart';
import 'search_controller.dart';
import 'sharing.dart';
import 'world_controller.dart';

/// The kinds of results that can be opened. To add one, add it here, in [_openResult], and in
/// `searchKind` and `searchKinds` of the texts. Any other one is ignored.
const _icons = {
  'country': Icons.public,
  'division': Icons.map_outlined,
  'city': Icons.location_city,
  'person': Icons.person_outline,
  'law': AppIcons.laws,
  'company': AppIcons.company,
  'institution': AppIcons.power,
  'creation': AppIcons.invention,
};

/// Opens the general search, with [text] if an address has one.
void openSearch(BuildContext context, WorldController world, {String? text}) {
  world.search.look(text ?? world.search.text);
  showModal<void>(
    context,
    name: WindowAddress.searchRoute,
    title: texts.search,
    maxWidth: 640,
    headerActions: const [ShareButton(iconOnly: true)],
    builder: (_) => SearchWindow(
      search: world.search,
      onOpen: (context, result) => _openResult(context, world, result),
    ),
  );
}

void _openResult(
  BuildContext context,
  WorldController world,
  SearchResult result,
) {
  switch (result.kind) {
    case 'country' || 'division' || 'city':
      world.openFound(result);
      Navigator.pop(context);
    case 'person':
      final cut = result.key.indexOf('/');
      openPerson(
        context,
        world.politics,
        KnownPerson(
          scheme: result.key.substring(0, cut),
          code: result.key.substring(cut + 1),
          name: result.name,
        ),
        world.today,
      );
    case 'law':
      openWindow(
        context,
        world.politics,
        world.people,
        'text:${result.key}',
        world.today,
      );
    case 'creation':
      openCreation(context, world.creations, world.people, result.key);
    case 'company' || 'institution':
      openOrganization(context, world, switch (result.kind) {
        'company' => OrganizationKind.companies,
        _ => OrganizationKind.institutions,
      }, result.key);
  }
}

/// Opens all that is known of a company, even if the map does not show it.
void openOrganization(
  BuildContext context,
  WorldController world,
  OrganizationKind kind,
  String id,
) => showModal<void>(
  context,
  name: WindowAddress.organization(kind, id),
  title: texts.searchKind(switch (kind) {
    OrganizationKind.companies => 'company',
    OrganizationKind.institutions => 'institution',
  }),
  maxWidth: 720,
  headerActions: const [ShareButton(iconOnly: true)],
  builder: (_) => PoliticsLoader(
    load: () => world.company(id, kind: kind),
    builder: (_, facts) =>
        CompanyHistory(facts: facts, kind: kind, showsName: true),
  ),
);

/// A field, and what has the name that is typed.
class SearchWindow extends StatelessWidget {
  const SearchWindow({super.key, required this.search, required this.onOpen});

  final FindController search;
  final void Function(BuildContext context, SearchResult result) onOpen;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: search,
    builder: (context, _) => Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      spacing: 12,
      children: [
        InputField(
          label: texts.searchLabel,
          value: search.text,
          autofocus: true,
          prefix: const Icon(Icons.search),
          suffix: search.text.isEmpty
              ? null
              : IconAction(
                  Icons.close,
                  texts.searchErase,
                  onPressed: () => search.type(''),
                ),
          onChanged: (text) => search.type(text ?? ''),
          onSubmitted: (_) => _openFirst(context),
        ),
        ..._found(context),
      ],
    ),
  );

  List<SearchResult> get _shown => [
    for (final result in search.results.value?.results ?? <SearchResult>[])
      if (_icons.containsKey(result.kind)) result,
  ];

  /// The key that ends the text opens the best result, once it is the one of this text.
  void _openFirst(BuildContext context) {
    if (search.isWaiting) return;
    final first = _shown.firstOrNull;
    if (first != null && _canOpen(first)) onOpen(context, first);
  }

  List<Widget> _found(BuildContext context) {
    if (search.isTooShort) return [Muted(texts.searchHint)];
    if (search.results.error case final error?) {
      return [Failure(error: error, onRetry: search.retry)];
    }
    if (search.results.value == null) return const [Waiting()];
    final kinds = [
      for (final one in search.kinds)
        if (_icons.containsKey(one.kind)) one,
    ];
    final shown = _shown;
    final total = switch (search.kind) {
      null => null,
      final kind => kinds.where((one) => one.kind == kind).firstOrNull?.total,
    };
    return [
      if (kinds.length > 1)
        ButtonStrip(
          children: [
            ShownButton(
              label: texts.searchAll,
              shown: search.kind == null,
              onPressed: () => search.choose(null),
            ),
            for (final (:kind, :total) in kinds)
              ShownButton(
                label: '${texts.searchKinds(kind)} (${formatNumber('$total')})',
                icon: _icons[kind],
                shown: search.kind == kind,
                onPressed: () => search.choose(kind),
              ),
          ],
        ),
      if (shown.isEmpty)
        search.isWaiting ? const Waiting() : Empty(texts.searchNothing)
      else
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [for (final result in shown) _row(context, result)],
        ),
      if (total != null && total > shown.length)
        Muted(texts.searchCut(shown.length)),
    ];
  }

  static bool _isTerritory(SearchResult result) =>
      const {'country', 'division', 'city'}.contains(result.kind);

  static bool _canOpen(SearchResult result) =>
      !_isTerritory(result) || result.map != null;

  Widget _row(BuildContext context, SearchResult result) => ListRow(
    label: sentence(result.name),
    detail: [
      texts.searchKind(result.kind),
      if (result.detail.isNotEmpty)
        result.detail.split(' · ').map(named).join(' · '),
      ?switch ((result.firstDay, result.lastDay)) {
        (_, null) => null,
        (null, final last?) => texts.searchUntil('${last.year}'),
        (final first?, final last?) => texts.searchPeriod(
          '${first.year}',
          '${last.year}',
        ),
      },
      if (!_canOpen(result)) texts.searchNotDrawn,
    ].join(' · '),
    leading: Icon(_icons[result.kind]),
    trailing: _canOpen(result) ? const Icon(Icons.chevron_right) : null,
    onTap: _canOpen(result) ? () => onOpen(context, result) : null,
  );
}
