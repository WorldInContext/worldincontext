import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'address.dart';
import 'api.dart';
import 'economy/companies_panel.dart';
import 'icons.dart';
import 'languages.dart';
import 'links_api.dart';
import 'links_section.dart';
import 'format.dart';
import 'parts.dart';
import 'politics/politics_view.dart';
import 'sharing.dart';

/// What the panels need to go from a monument to its companies, and from a company to its
/// monuments.
class Ties {
  const Ties(this.api, {required this._day, required this.onMap});

  final WorldApi api;

  final DateTime Function() _day;
  DateTime get day => _day();

  /// Shows a monument on the map.
  final ValueChanged<PartyPage> onMap;
}

/// The links of [party], such as who owns a monument. Nothing at all when none is known.
class TiesSection extends StatelessWidget {
  const TiesSection({super.key, required this.ties, required this.party});

  final Ties ties;
  final Party party;

  @override
  Widget build(BuildContext context) => PoliticsLoader(
    key: ValueKey((party, ties.day)),
    load: () => ties.api.links.of(party, day: ties.day),
    failed: texts.tiesFailed,
    builder: (context, links) => links.groups.isEmpty
        ? const SizedBox.shrink()
        : Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 12,
            children: [
              for (final group in links.groups)
                LinkGroupCard(
                  group,
                  source: links.sources[group.source],
                  onPartner: (partner) => partner.isTerritory
                      ? null
                      : () => openParty(context, ties, partner),
                ),
              for (final source in links.sources.values) SourceCard(source),
            ],
          ),
  );
}

/// Opens all that is known of a company, or the links of anything else.
void openParty(BuildContext context, Ties ties, Party party) {
  final page = party.page;
  if (page != null && page.isCompany) {
    return openOrganization(context, ties, OrganizationKind.companies, page.id);
  }
  showModal<void>(
    context,
    title: sentence(party.name),
    maxWidth: 720,
    builder: (context) => Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (page != null)
          Align(
            alignment: Alignment.centerLeft,
            child: ActionButton(
              label: texts.seeOnMap,
              icon: AppIcons.heritage,
              variant: Variant.tonal,
              size: ControlSize.small,
              onPressed: () {
                Navigator.popUntil(context, (route) => route.isFirst);
                ties.onMap(page);
              },
            ),
          ),
        TiesSection(ties: ties, party: party),
        ItemLinks(party.key),
      ],
    ),
  );
}

/// Opens all that is known of a company, even if the map does not show it.
void openOrganization(
  BuildContext context,
  Ties ties,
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
    load: () => ties.api.company(id, kind: kind),
    failed: texts.companyFailed,
    builder: (_, facts) =>
        CompanyHistory(facts: facts, kind: kind, ties: ties, showsName: true),
  ),
);
