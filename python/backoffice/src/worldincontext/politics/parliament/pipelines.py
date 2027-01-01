"""The chambers of the world, each from its own source.

To add a chamber, write a provider that yields the facts of ``django_parliament.loading``, and a
few pipelines with its ``House``, that also gives the layout of its room. Nothing else knows which
chambers exist.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta

from data_bridge import Fact, Rejection
from django.db.models import Count
from django_data_bridge import Pipeline
from django_data_coverage.models import Authority
from django_parliament.loading import BallotFact, GroupFact, ParliamentLoader, SittingFact, TextFact
from django_parliament.models import AgendaItem, Chamber, Group, Sitting, Text, TextStep
from django_temporal_core.models import Source

from worldincontext.economy.companies.pipelines import CompanyPipeline
from worldincontext.politics.parliament.publication import publish_parliament
from worldincontext.providers.assemblee import CHAMBER, AssembleeProvider
from worldincontext.providers.bundestag import CHAMBER as BUNDESTAG_CODE
from worldincontext.providers.bundestag import BundestagProvider
from worldincontext.providers.bundestag_reports import BundestagReportsProvider
from worldincontext.providers.congress import HOUSE, HouseProvider, SenateProvider
from worldincontext.providers.congress import SENATE as US_SENATE
from worldincontext.providers.congress_bills import CongressBillsProvider
from worldincontext.providers.dip import DipProvider, find_documents
from worldincontext.providers.former import fetch_the_rest
from worldincontext.providers.hatvp import HatvpProvider
from worldincontext.providers.legi import LegiProvider
from worldincontext.providers.sejm import CHAMBER as SEJM_CODE
from worldincontext.providers.sejm import SejmProvider
from worldincontext.providers.senat import CHAMBER as SENATE
from worldincontext.providers.senat import SenatProvider
from worldincontext.providers.senat_reports import SenatReportsProvider
from worldincontext.providers.uk_parliament import (
    COMMONS,
    LORDS,
    CommonsVotesProvider,
    LordsVotesProvider,
    SittingsProvider,
)
from worldincontext.providers.wikidata_institutions import WikidataInstitutionsProvider
from worldincontext.sources import declare_source
from worldincontext.territories import find_country


@dataclass(frozen=True)
class House:
    """A chamber, and the ISO code of the country that it represents."""

    code: str
    name: str
    country: str
    timezone: str
    url: str
    #: One of ``Chamber.Layout``.
    layout: str


class _PoliticsPipeline(Pipeline):
    #: Page that a reader can open to find the facts.
    page: str

    def get_sink(self):
        return ParliamentLoader(self.code)

    def prepare(self):
        declare_source(self)


class DeclarationPipeline(_PoliticsPipeline):
    """What people declare of their interests, for a provider that yields ``DeclarationFact``."""

    def facts(self, records, dataset):
        for record in records:
            if not isinstance(record, Rejection):
                record = Fact(f"declaration/{record.code}", record)
            yield record


class ParliamentPipeline(_PoliticsPipeline):
    house: House
    #: Other chambers whose texts it gives, or votes on.
    other_houses: tuple[House, ...] = ()

    def facts(self, records, dataset):
        """Leave out what the source refers to without giving it, such as a text yet to come.

        Once that is known the fact changes, so the next run completes it.
        """
        known = {
            GroupFact: set(self._codes(Group, "legislature__chamber")),
            SittingFact: set(self._codes(Sitting)),
        }
        texts = self._get_texts()
        elsewhere = Text.objects.exclude(chamber__code=self.house.code)
        elsewhere = set(elsewhere.exclude(url="").values_list("url", flat=True))
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            if type(record) in known:
                known[type(record)].add(record.code)
            if isinstance(record, TextFact):
                texts.add((record.chamber, record.code))
                if record.same_as not in elsewhere:
                    record = replace(record, same_as="")
            elif isinstance(record, SittingFact):
                record = _complete_sitting(record, texts)
            elif isinstance(record, BallotFact):
                record = _complete_ballot(record, texts, known[SittingFact], known[GroupFact])
            name = type(record).__name__.removesuffix("Fact").lower()
            yield Fact(f"{name}/{getattr(record, 'code', None) or record.sitting}", record)

    def _get_houses(self):
        return (self.house, *self.other_houses)

    def _get_texts(self):
        codes = [house.code for house in self._get_houses()]
        texts = Text.objects.filter(chamber__code__in=codes)
        return set(texts.values_list("chamber__code", "code"))

    def _codes(self, model, chamber="chamber"):
        rows = model.objects.filter(**{f"{chamber}__code": self.house.code})
        return rows.values_list("code", flat=True)

    def prepare(self):
        super().prepare()
        for house in self._get_houses():
            chamber, _ = Chamber.objects.get_or_create(
                code=house.code,
                defaults={
                    "name": house.name,
                    "timezone": house.timezone,
                    "url": house.url,
                    "layout": house.layout,
                },
            )
            places = find_country(house.country)
            # Without borders there is no place yet: the first run after them gives it.
            if len(places) == 1 and chamber.place_key != places[0]:
                chamber.place_kind, chamber.place_key = "territory", places[0]
                chamber.save()

    def finish(self, dataset):
        publish_parliament(Source.objects.get(code=self.code))


class FormerFilePipeline(_PoliticsPipeline):
    """For a provider that starts from the file of the last time, not to ask for all of it again."""

    keep_files = 1

    def fetch(self, dataset, path):
        return fetch_the_rest(self.provider, dataset, path)


class ManyFilesPipeline(FormerFilePipeline, ParliamentPipeline):
    """For a source with a file for each vote."""


def _complete_sitting(sitting, texts):
    return replace(
        sitting,
        agenda=tuple(
            item if (sitting.chamber, item.text) in texts else item._replace(text="")
            for item in sitting.agenda
        ),
    )


def _link_ballot(record, texts):
    """With the only text that its title names, if it is a ballot."""
    if not isinstance(record, BallotFact):
        return record
    found = {texts[url] for url in find_documents(record.title) if url in texts}
    return replace(record, text=found.pop()) if len(found) == 1 else record


#: Left out of the titles: a ballot and the file of its text do not always name them alike.
_KIND_OF_TEXT = re.compile(
    r"^(projet|proposition) de (loi|résolution)( organique| européenne)?|\(loi organique\)", re.I
)
_ORGANIC = re.compile("(projet|proposition) de loi organique", re.I)


def _to_words(text):
    return f" {' '.join(re.findall(r'\w+', text.lower().replace('œ', 'oe')))} "


def _name_text(title, kind):
    """The words of its title, and if it is an organic law: an ordinary one often has its name."""
    return _to_words(_KIND_OF_TEXT.sub("", title)), "organique" in f"{title} {kind}".lower()


def _link_by_agenda(records, names, agendas):
    """With the text on the agenda of their sitting whose title theirs repeats, for the ballots.

    ``names`` are those of the known texts, and ``agendas`` the texts of the known sittings, by
    code. Those of ``records`` are added.
    """
    for record in records:
        if isinstance(record, TextFact):
            names[record.code] = _name_text(record.title, record.kind)
        elif isinstance(record, SittingFact):
            agendas[record.code] = {item.text for item in record.agenda if item.text}
        elif isinstance(record, BallotFact) and not record.text:
            words, is_organic = _to_words(record.title), bool(_ORGANIC.search(record.title))
            found = {}
            for code in agendas.get(record.sitting, ()):
                title, organic = names.get(code, ("", False))
                if title.strip() and title in words and organic == is_organic:
                    found.setdefault(len(title), []).append(code)
            # The title of a text can start like that of another one: the longest is the right one.
            if found and len(codes := found[max(found)]) == 1:
                record = replace(record, text=codes[0])
        yield record


def _complete_ballot(ballot, texts, sittings, groups):
    has_text = (ballot.text_chamber or ballot.chamber, ballot.text) in texts
    return replace(
        ballot,
        text=ballot.text if has_text else "",
        text_chamber=ballot.text_chamber if has_text else "",
        sitting=ballot.sitting if ballot.sitting in sittings else "",
        groups=tuple(item for item in ballot.groups if item.group in groups),
        votes=tuple(
            vote if vote.group in groups else vote._replace(group="") for vote in ballot.votes
        ),
    )


SENAT = House(
    code=SENATE,
    name="Sénat",
    country="FRA",
    timezone="Europe/Paris",
    url="https://www.senat.fr/",
    layout=Chamber.Layout.SEMICIRCLE,
)
BUNDESTAG = House(
    code=BUNDESTAG_CODE,
    name="Bundestag",
    country="DEU",
    timezone="Europe/Berlin",
    url="https://www.bundestag.de/",
    layout=Chamber.Layout.SEMICIRCLE,
)
US_HOUSE = House(
    code=HOUSE,
    name="Chambre des représentants des États-Unis",
    country="USA",
    timezone="America/New_York",
    url="https://www.house.gov/",
    layout=Chamber.Layout.SEMICIRCLE,
)
US_SENATE_HOUSE = House(
    code=US_SENATE,
    name="Sénat des États-Unis",
    country="USA",
    timezone="America/New_York",
    url="https://www.senate.gov/",
    layout=Chamber.Layout.SEMICIRCLE,
)
UK_COMMONS = House(
    code=COMMONS,
    name="Chambre des communes",
    country="GBR",
    timezone="Europe/London",
    url="https://www.parliament.uk/business/commons/",
    layout=Chamber.Layout.BENCHES,
)
UK_LORDS = House(
    code=LORDS,
    name="Chambre des lords",
    country="GBR",
    timezone="Europe/London",
    url="https://www.parliament.uk/business/lords/",
    layout=Chamber.Layout.BENCHES,
)
SEJM = House(
    code=SEJM_CODE,
    name="Diète de Pologne",
    country="POL",
    timezone="Europe/Warsaw",
    url="https://www.sejm.gov.pl/",
    layout=Chamber.Layout.SEMICIRCLE,
)
ASSEMBLEE = House(
    code=CHAMBER,
    name="Assemblée nationale",
    country="FRA",
    timezone="Europe/Paris",
    url="https://www.assemblee-nationale.fr/",
    layout=Chamber.Layout.SEMICIRCLE,
)


class AssembleePipeline(ParliamentPipeline):
    house = ASSEMBLEE
    page = AssembleeProvider.site_url
    needs = ("assemblee-people",)
    keep_files = 1

    def facts(self, records, dataset):
        """The source only says since October 2025 which text a ballot is about.

        A text can go on in the next legislature: the files of both have it, and those of the
        latest one have more steps. Whichever comes first, they are the ones to keep.
        """
        texts = Text.objects.filter(chamber__code=CHAMBER)
        names = {
            code: _name_text(title, kind)
            for code, title, kind in texts.values_list("code", "title", "kind")
        }
        agendas = defaultdict(set)
        items = AgendaItem.objects.filter(sitting__chamber__code=CHAMBER).exclude(text=None)
        for sitting, text in items.values_list("sitting__code", "text__code"):
            agendas[sitting].add(text)
        followed = texts.exclude(source__code=self.code).annotate(known=Count("steps"))
        followed = dict(followed.values_list("code", "known"))
        records = (
            record
            for record in _link_by_agenda(records, names, agendas)
            if not isinstance(record, TextFact) or followed.get(record.code, 0) <= len(record.steps)
        )
        return super().facts(records, dataset)


class AssembleePeople(AssembleePipeline):
    code = "assemblee-people"
    name = "Assemblée nationale : députés, groupes et législatures"
    provider = AssembleeProvider("people")
    needs = ("natural-earth",)  # France
    refresh_every = timedelta(days=1)


class AssembleeTextsPipeline(AssembleePipeline):
    revision = 3  # The steps of the texts, and the texts of the ballots
    after = ("senat",)  # It follows the laws of both chambers.


class AssembleeTexts(AssembleeTextsPipeline):
    code = "assemblee-texts"
    name = "Assemblée nationale : dossiers législatifs"
    provider = AssembleeProvider("texts", legislature=17)
    refresh_every = timedelta(days=1)


class AssembleeSittings(AssembleePipeline):
    code = "assemblee-sittings"
    name = "Assemblée nationale : agenda des séances et des commissions"
    provider = AssembleeProvider("sittings", legislature=17)
    after = ("assemblee-texts",)
    refresh_every = timedelta(hours=6)


class AssembleeBallots(AssembleePipeline):
    code = "assemblee-ballots"
    name = "Assemblée nationale : scrutins et votes de chaque député"
    provider = AssembleeProvider("ballots", legislature=17)
    revision = 2  # The texts of the ballots
    after = ("assemblee-texts", "assemblee-sittings")
    refresh_every = timedelta(hours=6)


class AssembleeReports(AssembleePipeline):
    code = "assemblee-reports"
    name = "Assemblée nationale : comptes rendus des débats"
    provider = AssembleeProvider("reports", legislature=17)
    needs = ("assemblee-sittings",)
    refresh_every = timedelta(days=1)


# Past legislatures no longer change: once is enough.


class Assemblee14(AssembleeTextsPipeline):
    code = "assemblee-14"
    name = "Assemblée nationale, 2012-2017 : dossiers et scrutins"
    provider = AssembleeProvider("texts", "ballots", legislature=14)


class Assemblee15(AssembleeTextsPipeline):
    code = "assemblee-15"
    name = "Assemblée nationale, 2017-2022 : dossiers, agenda et scrutins"
    provider = AssembleeProvider("texts", "sittings", "ballots", legislature=15)


class Assemblee16(AssembleeTextsPipeline):
    code = "assemblee-16"
    name = "Assemblée nationale, 2022-2024 : dossiers, agenda et scrutins"
    provider = AssembleeProvider("texts", "sittings", "ballots", legislature=16)


class AssembleeReports15(AssembleePipeline):
    code = "assemblee-reports-15"
    name = "Assemblée nationale, 2017-2022 : comptes rendus des débats"
    provider = AssembleeProvider("reports", legislature=15)
    needs = ("assemblee-15",)


class AssembleeReports16(AssembleePipeline):
    code = "assemblee-reports-16"
    name = "Assemblée nationale, 2022-2024 : comptes rendus des débats"
    provider = AssembleeProvider("reports", legislature=16)
    needs = ("assemblee-16",)


class HatvpDeclarations(DeclarationPipeline):
    code = "hatvp-declarations"
    name = "Intérêts déclarés par les députés et les sénateurs (HATVP)"
    provider = HatvpProvider()
    page = "https://www.hatvp.fr/consulter-les-declarations/"
    needs = ("assemblee-people",)
    after = ("senat",)
    refresh_every = timedelta(days=7)
    keep_files = 1


class WikidataInstitutions(CompanyPipeline):
    """Where power sits on the map, in the domain ``institutions``.

    To add an official directory, write a pipeline like this one: the sources are then crossed
    and ranked as those of the companies are.
    """

    code = "wikidata-institutions"
    name = "Lieux de pouvoir : parlements, ministères, hautes cours (Wikidata)"
    provider = WikidataInstitutionsProvider()
    authority = Authority.COMMUNITY
    domain = "institutions"


class Senat(ParliamentPipeline):
    code = "senat"
    name = "Sénat : groupes, textes, séances et votes de chaque sénateur"
    house = SENAT
    page = SenatProvider.site_url
    provider = SenatProvider()
    revision = 2  # All the texts, and their steps
    needs = ("natural-earth",)  # France
    refresh_every = timedelta(days=1)
    keep_files = 1


class Legi(FormerFilePipeline):
    """Completes the laws that the Senate follows, the only ones that are kept."""

    code = "legi"
    name = "Dates d'application des lois françaises (LEGI)"
    provider = LegiProvider()
    page = LegiProvider.documentation_url
    needs = ("senat",)
    refresh_every = timedelta(days=1)
    max_duration = timedelta(hours=6)  # The first time, more than 1 GB from a slow server.

    def facts(self, records, dataset):
        laws = Text.objects.filter(chamber__code=SENATE).exclude(law_number="")
        known = set(laws.values_list("law_number", flat=True))
        for record in records:
            if isinstance(record, Rejection):
                yield record
            elif record.law_number in known:
                yield Fact(f"steps/{record.law_number}", record)


class SenatReportsPipeline(ParliamentPipeline):
    house = SENAT
    page = SenatReportsProvider.documentation_url
    needs = ("senat",)
    keep_files = 1


class SenatReports(SenatReportsPipeline):
    code = "senat-reports"
    name = "Sénat : comptes rendus des débats"
    provider = SenatReportsProvider(date(2026, 10, 1))
    refresh_every = timedelta(days=1)


# One import per period, so that each one is short. The past ones hardly change: once is enough.


class SenatReports2023(SenatReportsPipeline):
    code = "senat-reports-2023"
    name = "Sénat, 2023-2026 : comptes rendus des débats"
    provider = SenatReportsProvider(date(2023, 10, 1), date(2026, 9, 30))


class SenatReports2020(SenatReportsPipeline):
    code = "senat-reports-2020"
    name = "Sénat, 2020-2023 : comptes rendus des débats"
    provider = SenatReportsProvider(date(2020, 10, 1), date(2023, 9, 30))


class SenatReports2017(SenatReportsPipeline):
    code = "senat-reports-2017"
    name = "Sénat, 2017-2020 : comptes rendus des débats"
    provider = SenatReportsProvider(date(2017, 10, 1), date(2020, 9, 30))


class SenatReports2014(SenatReportsPipeline):
    code = "senat-reports-2014"
    name = "Sénat, 2014-2017 : comptes rendus des débats"
    provider = SenatReportsProvider(date(2014, 10, 1), date(2017, 9, 30))


class SenatReports2011(SenatReportsPipeline):
    code = "senat-reports-2011"
    name = "Sénat, 2011-2014 : comptes rendus des débats"
    provider = SenatReportsProvider(date(2011, 10, 1), date(2014, 9, 30))


class SenatReports2008(SenatReportsPipeline):
    code = "senat-reports-2008"
    name = "Sénat, 2008-2011 : comptes rendus des débats"
    provider = SenatReportsProvider(date(2008, 10, 1), date(2011, 9, 30))


class SenatReports2004(SenatReportsPipeline):
    code = "senat-reports-2004"
    name = "Sénat, 2004-2008 : comptes rendus des débats"
    # Until then, the reports do not identify those who speak.
    provider = SenatReportsProvider(date(2004, 3, 5), date(2008, 9, 30))


class BundestagTextsPipeline(ParliamentPipeline):
    """The votes are linked to the texts again each time that these change."""

    house = BUNDESTAG
    page = DipProvider.site_url
    needs = ("natural-earth",)  # Germany
    keep_files = 1


class BundestagTexts(BundestagTextsPipeline):
    code = "bundestag-texts"
    name = "Bundestag et Bundesrat : lois et leur parcours"
    provider = DipProvider(21)
    followed_by = ("bundestag",)
    refresh_every = timedelta(days=1)


class BundestagTexts20(BundestagTextsPipeline):
    code = "bundestag-texts-20"
    name = "Bundestag et Bundesrat, 2021-2025 : lois et leur parcours"
    provider = DipProvider(20)
    followed_by = ("bundestag-20",)
    refresh_every = timedelta(days=30)  # Treaties start to apply years later.


class BundestagTexts19(BundestagTextsPipeline):
    code = "bundestag-texts-19"
    name = "Bundestag et Bundesrat, 2017-2021 : lois et leur parcours"
    provider = DipProvider(19)
    followed_by = ("bundestag-19",)


class BundestagTexts18(BundestagTextsPipeline):
    code = "bundestag-texts-18"
    name = "Bundestag et Bundesrat, 2013-2017 : lois et leur parcours"
    provider = DipProvider(18)
    followed_by = ("bundestag-18",)


class BundestagTexts17(BundestagTextsPipeline):
    code = "bundestag-texts-17"
    name = "Bundestag et Bundesrat, 2009-2013 : lois et leur parcours"
    provider = DipProvider(17)
    followed_by = ("bundestag-17",)


class BundestagPipeline(ManyFilesPipeline):
    house = BUNDESTAG
    page = BundestagProvider.site_url
    needs = ("natural-earth",)  # Germany

    def facts(self, records, dataset):
        """The title of a vote names the documents: each bill and amendment has its own one."""
        steps = TextStep.objects.filter(text__chamber__code=BUNDESTAG_CODE).exclude(url="")
        # A committee can report on several texts at once.
        steps = steps.exclude(kind=TextStep.Kind.COMMITTEE)
        texts = dict(steps.values_list("url", "text__code"))
        return super().facts((_link_ballot(record, texts) for record in records), dataset)


class Bundestag(BundestagPipeline):
    code = "bundestag"
    name = "Bundestag : députés, groupes et votes nominatifs"
    revision = 2  # All the sittings
    provider = BundestagProvider(21)
    refresh_every = timedelta(days=1)


# Past terms no longer change: once is enough.


class Bundestag20(BundestagPipeline):
    code = "bundestag-20"
    name = "Bundestag, 2021-2025 : votes nominatifs"
    revision = 2  # All the sittings
    provider = BundestagProvider(20)


class Bundestag19(BundestagPipeline):
    code = "bundestag-19"
    name = "Bundestag, 2017-2021 : votes nominatifs"
    revision = 2  # All the sittings
    provider = BundestagProvider(19)


class Bundestag18(BundestagPipeline):
    code = "bundestag-18"
    name = "Bundestag, 2013-2017 : votes nominatifs"
    provider = BundestagProvider(18)


class Bundestag17(BundestagPipeline):
    code = "bundestag-17"
    name = "Bundestag, 2012-2013 : votes nominatifs"
    provider = BundestagProvider(17)


class BundestagReportsPipeline(ManyFilesPipeline):
    house = BUNDESTAG
    page = BundestagReportsProvider.site_url


class BundestagReports(BundestagReportsPipeline):
    code = "bundestag-reports"
    name = "Bundestag : comptes rendus des débats"
    provider = BundestagReportsProvider(21)
    needs = after = ("bundestag",)
    refresh_every = timedelta(days=1)


class BundestagReports20(BundestagReportsPipeline):
    code = "bundestag-reports-20"
    name = "Bundestag, 2021-2025 : comptes rendus des débats"
    provider = BundestagReportsProvider(20)
    needs = after = ("bundestag-20",)


class BundestagReports19(BundestagReportsPipeline):
    code = "bundestag-reports-19"
    name = "Bundestag, 2017-2021 : comptes rendus des débats"
    provider = BundestagReportsProvider(19)
    needs = after = ("bundestag-19",)


class CongressPipeline(ManyFilesPipeline):
    revision = 2  # The text of each vote
    needs = ("natural-earth",)  # The United States
    max_duration = timedelta(hours=1)


class UsHousePipeline(CongressPipeline):
    house = US_HOUSE
    other_houses = (US_SENATE_HOUSE,)
    page = HouseProvider.site_url


class UsSenatePipeline(CongressPipeline):
    house = US_SENATE_HOUSE
    other_houses = (US_HOUSE,)
    page = SenateProvider.site_url


class UsBillsPipeline(ParliamentPipeline):
    house = US_HOUSE
    other_houses = (US_SENATE_HOUSE,)
    page = CongressBillsProvider.site_url
    needs = ("natural-earth",)  # The United States
    keep_files = 1


# A Congress lasts two years. The next one is there before it starts, on 3 January.


class UsHouse120(UsHousePipeline):
    code = "us-house-120"
    name = "Chambre des représentants, 2027-2028 : votes nominatifs"
    provider = HouseProvider(120)
    after = ("us-bills-120",)
    refresh_every = timedelta(days=1)


class UsHouse119(UsHousePipeline):
    code = "us-house-119"
    name = "Chambre des représentants, 2025-2026 : votes nominatifs"
    provider = HouseProvider(119)
    after = ("us-bills-119",)
    refresh_every = timedelta(days=1)


class UsHouse118(UsHousePipeline):
    code = "us-house-118"
    name = "Chambre des représentants, 2023-2024 : votes nominatifs"
    provider = HouseProvider(118)
    after = ("us-bills-118",)


class UsHouse117(UsHousePipeline):
    code = "us-house-117"
    name = "Chambre des représentants, 2021-2022 : votes nominatifs"
    provider = HouseProvider(117)
    after = ("us-bills-117",)


class UsHouse116(UsHousePipeline):
    code = "us-house-116"
    name = "Chambre des représentants, 2019-2020 : votes nominatifs"
    provider = HouseProvider(116)
    after = ("us-bills-116",)


class UsSenate120(UsSenatePipeline):
    code = "us-senate-120"
    name = "Sénat des États-Unis, 2027-2028 : votes nominatifs"
    provider = SenateProvider(120)
    after = ("us-bills-120",)
    refresh_every = timedelta(days=1)


class UsSenate119(UsSenatePipeline):
    code = "us-senate-119"
    name = "Sénat des États-Unis, 2025-2026 : votes nominatifs"
    provider = SenateProvider(119)
    after = ("us-bills-119",)
    refresh_every = timedelta(days=1)


class UsSenate118(UsSenatePipeline):
    code = "us-senate-118"
    name = "Sénat des États-Unis, 2023-2024 : votes nominatifs"
    provider = SenateProvider(118)
    after = ("us-bills-118",)


class UsSenate117(UsSenatePipeline):
    code = "us-senate-117"
    name = "Sénat des États-Unis, 2021-2022 : votes nominatifs"
    provider = SenateProvider(117)
    after = ("us-bills-117",)


class UsSenate116(UsSenatePipeline):
    code = "us-senate-116"
    name = "Sénat des États-Unis, 2019-2020 : votes nominatifs"
    provider = SenateProvider(116)
    after = ("us-bills-116",)


class UsBills116(UsBillsPipeline):
    code = "us-bills-116"
    name = "Congrès des États-Unis, 2019-2020 : lois et textes"
    provider = CongressBillsProvider(116)


class UsBills117(UsBillsPipeline):
    code = "us-bills-117"
    name = "Congrès des États-Unis, 2021-2022 : lois et textes"
    provider = CongressBillsProvider(117)


class UsBills118(UsBillsPipeline):
    code = "us-bills-118"
    name = "Congrès des États-Unis, 2023-2024 : lois et textes"
    provider = CongressBillsProvider(118)


class UsBills119(UsBillsPipeline):
    code = "us-bills-119"
    name = "Congrès des États-Unis, 2025-2026 : lois et textes"
    provider = CongressBillsProvider(119)
    refresh_every = timedelta(days=1)


class UsBills120(UsBillsPipeline):
    code = "us-bills-120"
    name = "Congrès des États-Unis, 2027-2028 : lois et textes"
    may_be_empty = True  # until the Congress starts
    provider = CongressBillsProvider(120)
    refresh_every = timedelta(days=1)


class UkCommonsPipeline(ManyFilesPipeline):
    house = UK_COMMONS
    page = CommonsVotesProvider.site_url
    needs = ("natural-earth",)  # The United Kingdom
    max_duration = timedelta(hours=1)


class UkLordsPipeline(ManyFilesPipeline):
    house = UK_LORDS
    page = LordsVotesProvider.site_url
    needs = ("natural-earth",)  # The United Kingdom


class UkCommonsSittings(UkCommonsPipeline):
    code = "uk-commons-sittings"
    name = "Chambre des communes : séances et ordre du jour"
    provider = SittingsProvider(COMMONS, 59)
    page = SittingsProvider.site_url
    refresh_every = timedelta(hours=6)


class UkLordsSittings(UkLordsPipeline):
    code = "uk-lords-sittings"
    name = "Chambre des lords : séances et ordre du jour"
    provider = SittingsProvider(LORDS, 59)
    page = SittingsProvider.site_url
    refresh_every = timedelta(hours=6)


# The votes, by Parliament: the period between two general elections of the House of Commons.


class UkCommons(UkCommonsPipeline):
    code = "uk-commons"
    name = "Chambre des communes : votes de chaque membre"
    provider = CommonsVotesProvider(59)
    after = ("uk-commons-sittings",)
    refresh_every = timedelta(hours=6)


class UkCommons58(UkCommonsPipeline):
    code = "uk-commons-58"
    name = "Chambre des communes, 2019-2024 : votes de chaque membre"
    provider = CommonsVotesProvider(58)


class UkCommons57(UkCommonsPipeline):
    code = "uk-commons-57"
    name = "Chambre des communes, 2017-2019 : votes de chaque membre"
    provider = CommonsVotesProvider(57)


class UkCommons56(UkCommonsPipeline):
    code = "uk-commons-56"
    name = "Chambre des communes, 2016-2017 : votes de chaque membre"
    provider = CommonsVotesProvider(56)


class UkLords(UkLordsPipeline):
    code = "uk-lords"
    name = "Chambre des lords : votes de chaque membre"
    provider = LordsVotesProvider(59)
    after = ("uk-lords-sittings",)
    refresh_every = timedelta(hours=6)


class UkLords58(UkLordsPipeline):
    code = "uk-lords-58"
    name = "Chambre des lords, 2019-2024 : votes de chaque membre"
    provider = LordsVotesProvider(58)


class UkLords57(UkLordsPipeline):
    code = "uk-lords-57"
    name = "Chambre des lords, 2017-2019 : votes de chaque membre"
    provider = LordsVotesProvider(57)


class UkLords56(UkLordsPipeline):
    code = "uk-lords-56"
    name = "Chambre des lords, 2015-2017 : votes de chaque membre"
    provider = LordsVotesProvider(56)


class UkLords55(UkLordsPipeline):
    code = "uk-lords-55"
    name = "Chambre des lords, 2010-2015 : votes de chaque membre"
    provider = LordsVotesProvider(55)


class UkLords54(UkLordsPipeline):
    code = "uk-lords-54"
    name = "Chambre des lords, 2005-2010 : votes de chaque membre"
    provider = LordsVotesProvider(54)


class UkLords53(UkLordsPipeline):
    code = "uk-lords-53"
    name = "Chambre des lords, 2001-2005 : votes de chaque membre"
    provider = LordsVotesProvider(53)


class UkLords52(UkLordsPipeline):
    code = "uk-lords-52"
    name = "Chambre des lords, 1999-2001 : votes de chaque membre"
    provider = LordsVotesProvider(52)


class Sejm(ManyFilesPipeline):
    code = "pl-sejm"
    name = "Diète de Pologne : votes de chaque député et séances"
    house = SEJM
    provider = SejmProvider(10)
    page = SejmProvider.site_url
    needs = ("natural-earth",)  # Poland
    max_duration = timedelta(hours=9)  # The first time: about five hours, one vote at a time.
    refresh_every = timedelta(days=1)
