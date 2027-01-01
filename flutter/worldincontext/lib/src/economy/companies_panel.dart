import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import 'companies_controller.dart';
import '../format.dart';
import '../icons.dart';
import '../parts.dart';
import '../languages.dart';
import '../links_api.dart';
import '../ties.dart';

/// What changes from one kind of organization to the other.
extension OrganizationTexts on OrganizationKind {
  /// The one of this kind.
  T _of<T>(T companies, T institutions) => switch (this) {
    OrganizationKind.companies => companies,
    OrganizationKind.institutions => institutions,
  };

  IconData get icon => _of(AppIcons.company, AppIcons.power);
  String get title => _of(texts.companies, texts.institutions);

  /// What is counted, in several words.
  String get many => _of(texts.companiesMany, texts.institutionsMany);
  String get choose => _of(texts.companiesChoose, texts.institutionsChoose);
  String get none => _of(texts.companiesNone, texts.institutionsNone);
  String get limits => _of(texts.companiesLimits, texts.institutionsLimits);

  /// When a search finds nothing.
  String get nobody => _of(texts.companiesNobody, texts.institutionsNobody);
  String get activity => _of(texts.factActivity, texts.institutionKind);

  String count(int count) =>
      counted(count, _of(texts.companiesCount, texts.institutionsCount));

  String cut(int count) => _of(texts.companiesCut, texts.institutionsCut)(
    SearchList.most,
    formatNumber('$count'),
  );
}

/// The company that is open, or the list of those of the day.
class CompaniesPanel extends StatelessWidget {
  const CompaniesPanel({
    super.key,
    required this.companies,
    required this.ties,
  });

  final CompaniesController companies;
  final Ties ties;

  @override
  Widget build(BuildContext context) => switch (companies.open) {
    // The key starts each company at the top.
    final company? => _CompanyPanel(
      key: ValueKey(company.id),
      companies: companies,
      ties: ties,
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
    final kind = companies.kind;
    return Panel(
      title: texts.titleOn(kind.title, formatDay(companies.day)),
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
            Text(kind.choose),
          if (companies.companies.error case final error?)
            Failure(error: error, onRetry: companies.retry)
          else if (companies.companies.value case final found?)
            ..._found(found, kind)
          else
            const Waiting(),
        ],
      ),
    );
  }

  List<Widget> _found(Companies found, OrganizationKind kind) {
    if (found.companies.isEmpty) {
      return [Empty(kind.none)];
    }
    final shown = [...found.companies];
    // Nothing ranks the institutions: the API gives them in no order.
    if (kind == OrganizationKind.institutions) {
      shown.sort((a, b) => foldText(a.name).compareTo(foldText(b.name)));
    }
    return [
      Text(kind.count(found.total), style: bold),
      if (found.total > found.companies.length)
        Text(texts.onlyLargest(formatNumber('${found.companies.length}'))),
      Notice(icon: Icons.info_outline, message: kind.limits),
      SearchList(
        controller: companies,
        items: shown,
        textOf: (company) => '${company.name} ${company.place}',
        row: (company) => ListRow(
          label: formatCompany(company),
          detail: [
            if (company.place.isNotEmpty) company.place,
            if (company.activity.isNotEmpty) company.activity,
            if (!company.certain) texts.dateUnconfirmed,
          ].join(' · '),
          leading: Icon(kind.icon),
          onTap: () => companies.openCompany(company),
        ),
        label: texts.findNameOrCity,
        empty: kind.nobody,
        cut: kind.cut,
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
    required this.ties,
    required this.company,
  });

  final CompaniesController companies;
  final Ties ties;
  final CompanyPoint company;

  @override
  Widget build(BuildContext context) {
    final facts = companies.facts;
    return Panel(
      title: formatCompany(company),
      scrollable: true,
      actions: [
        IconAction(Icons.close, texts.backToList, onPressed: companies.close),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          if (facts.error case final error?)
            Failure(error: error, onRetry: companies.retry)
          else if (facts.value case final facts?)
            CompanyHistory(facts: facts, kind: companies.kind, ties: ties)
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
    required this.ties,
    this.showsName = false,
  });

  final List<CompanyFact> facts;
  final OrganizationKind kind;
  final Ties ties;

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
        Text(texts.companyHistory),
        for (final one in order)
          _FactsCard(
            one,
            kinds[one]!,
            title: one == 'activity' ? kind.activity : companyFactLabel(one),
          ),
        // What it owns or runs, such as monuments or media.
        for (final item in {
          for (final fact in facts)
            if (fact.scheme == 'wikidata') fact.value,
        }) ...[
          TiesSection(ties: ties, party: Party.organization(item)),
          ItemLinks(item),
        ],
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
                    if (fact.isApproximate ?? false) texts.roughMark,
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
