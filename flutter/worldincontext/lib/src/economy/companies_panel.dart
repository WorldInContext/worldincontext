import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import 'companies_controller.dart';
import '../format.dart';
import '../icons.dart';
import '../parts.dart';

/// What changes from one kind of organization to the other.
enum OrganizationTexts {
  companies(
    title: 'Sociétés',
    icon: AppIcons.company,
    one: 'société',
    many: 'sociétés',
    known: 'connue',
    none: 'Aucune société',
    limits:
        'Seules les grandes sociétés et les plus connues sont enregistrées : une zone '
        'vide ne veut pas dire qu’il n’y en avait pas.',
    order: 'les plus grandes',
    activity: 'Activité',
  ),
  institutions(
    title: 'Lieux de pouvoir',
    icon: AppIcons.power,
    one: 'lieu',
    many: 'lieux',
    known: 'connu',
    none: 'Aucun lieu',
    limits:
        'Parlements, ministères, hautes cours et sièges de fonctions publiques. La liste est '
        'incomplète, et la date d’un déménagement manque souvent.',
    order: 'par ordre alphabétique',
    activity: 'Nature',
  );

  const OrganizationTexts({
    required this.title,
    required this.icon,
    required this.one,
    required this.many,
    required this.known,
    required this.none,
    required this.limits,
    required this.order,
    required this.activity,
  });

  factory OrganizationTexts.of(OrganizationKind kind) => switch (kind) {
    OrganizationKind.companies => companies,
    OrganizationKind.institutions => institutions,
  };

  final String title, one, many, known, none, limits, order, activity;
  final IconData icon;
}

/// The company that is open, or the list of those of the day.
class CompaniesPanel extends StatelessWidget {
  const CompaniesPanel({super.key, required this.companies});

  final CompaniesController companies;

  @override
  Widget build(BuildContext context) => switch (companies.open) {
    // The key starts each company at the top.
    final company? => _CompanyPanel(
      key: ValueKey(company.id),
      companies: companies,
      company: company,
    ),
    null => _ListPanel(companies: companies),
  };
}

class _ListPanel extends StatefulWidget {
  const _ListPanel({required this.companies});

  final CompaniesController companies;

  @override
  State<_ListPanel> createState() => _ListPanelState();
}

class _ListPanelState extends State<_ListPanel> {
  /// Beyond this, the user looks for one by its name.
  static const _rows = 100;

  String _search = '';

  @override
  Widget build(BuildContext context) {
    final companies = widget.companies;
    final texts = OrganizationTexts.of(companies.kind!);
    return Panel(
      title: '${texts.title} au ${formatDay(companies.day)}',
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (companies.territory case final territory?)
            Align(
              alignment: Alignment.centerLeft,
              child: ActionButton(
                label: '${formatNames(territory.names)} : revenir au monde',
                icon: Icons.public,
                size: ControlSize.small,
                variant: Variant.outlined,
                tone: Tone.neutral,
                onPressed: () => companies.lookIn(null),
              ),
            )
          else
            Text(
              'Choisissez un territoire sur la carte pour ne voir que ses ${texts.many}.',
            ),
          if (companies.companies.error case final error?)
            Failure(error: error, onRetry: companies.retry)
          else if (companies.companies.value case final found?)
            ..._found(found, texts)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _found(Companies found, OrganizationTexts texts) {
    if (found.companies.isEmpty) {
      return [Empty('${texts.none} ${texts.known} à cette date.')];
    }
    final search = foldText(_search.trim());
    final companies = [
      for (final company in found.companies)
        if (foldText('${company.name} ${company.place}').contains(search))
          company,
    ];
    // Nothing ranks the institutions: the API gives them in no order.
    if (texts == OrganizationTexts.institutions) {
      companies.sort((a, b) => foldText(a.name).compareTo(foldText(b.name)));
    }
    return [
      Text(
        formatCount(
          found.total,
          '${texts.one} ${texts.known}',
          '${texts.many} ${texts.known}s',
        ),
        style: const TextStyle(fontWeight: FontWeight.w700),
      ),
      if (found.total > found.companies.length)
        Text(
          'Seules les ${formatNumber('${found.companies.length}')} plus grandes sont affichées.',
        ),
      Notice(icon: Icons.info_outline, message: texts.limits),
      if (found.companies.length > _rows)
        InputField(
          label: 'Trouver un nom ou une ville',
          value: _search,
          onChanged: (text) => setState(() => _search = text ?? ''),
        ),
      if (companies.isEmpty)
        Empty('${texts.none} de ce nom ou de cette ville.')
      else
        Column(
          children: [
            for (final company in companies.take(_rows))
              ListRow(
                label: formatCompany(company),
                detail: [
                  if (company.place.isNotEmpty) company.place,
                  if (company.activity.isNotEmpty) company.activity,
                  if (!company.certain) 'date non confirmée',
                ].join(' · '),
                leading: Icon(texts.icon),
                onTap: () => widget.companies.openCompany(company),
              ),
          ],
        ),
      if (companies.length > _rows)
        Text(
          'Affichage de $_rows ${texts.many} sur '
          '${formatNumber('${companies.length}')}, ${texts.order}.',
        ),
      for (final source in found.sources) SourceCard(source),
    ];
  }
}

class _CompanyPanel extends StatelessWidget {
  const _CompanyPanel({
    super.key,
    required this.companies,
    required this.company,
  });

  final CompaniesController companies;
  final CompanyPoint company;

  @override
  Widget build(BuildContext context) {
    final facts = companies.facts;
    return Panel(
      title: formatCompany(company),
      scrollable: true,
      actions: [
        ActionButton(
          label: 'Revenir à la liste',
          icon: Icons.close,
          iconOnly: true,
          variant: Variant.plain,
          tone: Tone.neutral,
          onPressed: companies.close,
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (facts.error case final error?)
            Failure(error: error, onRetry: companies.retry)
          else if (facts.value case final facts?)
            ..._history(facts)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _history(List<CompanyFact> facts) {
    final kinds = <String, List<CompanyFact>>{};
    final sources = <String, Source>{};
    for (final fact in facts) {
      kinds.putIfAbsent(fact.kind, () => []).add(fact);
      sources[fact.source.name] = fact.source;
    }
    // What is not in the list comes after it, as it is.
    final order = [
      ...companyFactKinds.where(kinds.containsKey),
      ...kinds.keys.where((kind) => !companyFactKinds.contains(kind)),
    ];
    return [
      const Text('Toute l’histoire connue, du plus récent au plus ancien.'),
      for (final kind in order)
        _FactsCard(
          kind,
          kinds[kind]!,
          title: kind == 'activity'
              ? OrganizationTexts.of(companies.kind!).activity
              : companyFactLabel(kind),
        ),
      for (final source in sources.values) SourceCard(source),
    ];
  }
}

/// What the sources say on one subject. They can disagree, so each one is named.
class _FactsCard extends StatelessWidget {
  const _FactsCard(this.kind, this.facts, {required this.title});

  final String kind, title;
  final List<CompanyFact> facts;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 8,
        children: [
          Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
          for (final fact in facts)
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SelectableText(formatCompanyFact(fact)),
                Text(
                  [
                    // The period of an existence is its value, and a number does not expire.
                    if (kind != 'life' && kind != 'code')
                      formatSpan(fact.from, fact.to),
                    if (fact.isApproximate ?? false) 'repère approximatif',
                    fact.source.publisher,
                  ].join(' · '),
                  style: TextStyle(fontSize: 12, color: muted),
                ),
              ],
            ),
        ],
      ),
    );
  }
}
