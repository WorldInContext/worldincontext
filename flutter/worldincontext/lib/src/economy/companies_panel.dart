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

class _ListPanel extends StatelessWidget {
  const _ListPanel({required this.companies});

  final CompaniesController companies;

  @override
  Widget build(BuildContext context) {
    final texts = OrganizationTexts.of(companies.kind);
    return Panel(
      title: '${texts.title} au ${formatDay(companies.day)}',
      scrollable: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (companies.territory case final territory?)
            BackToWorld(
              formatNames(territory.names),
              onPressed: () => companies.lookIn(null),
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
    final shown = [...found.companies];
    // Nothing ranks the institutions: the API gives them in no order.
    if (texts == OrganizationTexts.institutions) {
      shown.sort((a, b) => foldText(a.name).compareTo(foldText(b.name)));
    }
    return [
      Text(
        formatCount(
          found.total,
          '${texts.one} ${texts.known}',
          '${texts.many} ${texts.known}s',
        ),
        style: bold,
      ),
      if (found.total > found.companies.length)
        Text(
          'Seules les ${formatNumber('${found.companies.length}')} plus grandes sont affichées.',
        ),
      Notice(icon: Icons.info_outline, message: texts.limits),
      SearchList(
        controller: companies,
        items: shown,
        textOf: (company) => '${company.name} ${company.place}',
        row: (company) => ListRow(
          label: formatCompany(company),
          detail: [
            if (company.place.isNotEmpty) company.place,
            if (company.activity.isNotEmpty) company.activity,
            if (!company.certain) 'date non confirmée',
          ].join(' · '),
          leading: Icon(texts.icon),
          onTap: () => companies.openCompany(company),
        ),
        label: 'Trouver un nom ou une ville',
        empty: '${texts.none} de ce nom ou de cette ville.',
        cut: (count) =>
            'Affichage de ${SearchList.most} ${texts.many} sur '
            '${formatNumber('$count')}, ${texts.order}.',
      ),
      for (final source in found.sources)
        SourceCard(source, showsAuthority: true),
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
        IconAction(
          Icons.close,
          'Revenir à la liste',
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
            CompanyHistory(facts: facts, kind: companies.kind)
          else
            const Waiting(),
        ],
      ),
    );
  }
}

/// Everything that is known of a company, whatever the day.
class CompanyHistory extends StatelessWidget {
  const CompanyHistory({
    super.key,
    required this.facts,
    required this.kind,
    this.showsName = false,
  });

  final List<CompanyFact> facts;
  final OrganizationKind kind;

  /// When nothing above says which company it is.
  final bool showsName;

  @override
  Widget build(BuildContext context) {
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
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (showsName)
          if (kinds['name']?.first case final name?)
            Text(formatCompanyFact(name), style: bold),
        const Text('Toute l’histoire connue, du plus récent au plus ancien.'),
        for (final one in order)
          _FactsCard(
            one,
            kinds[one]!,
            title: one == 'activity'
                ? OrganizationTexts.of(kind).activity
                : companyFactLabel(one),
          ),
        for (final source in sources.values)
          SourceCard(source, showsAuthority: true),
      ],
    );
  }
}

/// What the sources say on one subject. They can disagree, so each one is named.
class _FactsCard extends StatelessWidget {
  const _FactsCard(this.kind, this.facts, {required this.title});

  final String kind, title;
  final List<CompanyFact> facts;

  @override
  Widget build(BuildContext context) {
    return Surface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 8,
        children: [
          Text(title, style: bold),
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
                  style: mutedStyle(context),
                ),
              ],
            ),
        ],
      ),
    );
  }
}
