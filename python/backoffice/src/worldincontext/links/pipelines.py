"""The links between countries, one source at a time.

To add one, write a provider that yields ``LinkRecord``, then a ``LinkPipeline`` with its kinds.
The model, the API and the application do not change.
"""

from dataclasses import dataclass
from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_geography_core.models import Territory
from django_links.loading import End, LinkFact, LinkLoader
from django_links.models import Kind

from worldincontext.links.records import OFF_THE_MAP, OWNS
from worldincontext.providers.cepii import ARMS, EXPORTS, BaciProvider
from worldincontext.providers.eu_sanctions import SANCTIONS, EuSanctionsProvider
from worldincontext.providers.eurostat_visitors import VISITORS, EurostatVisitorsProvider
from worldincontext.providers.un_migrants import MIGRANTS, UnitedNationsMigrantsProvider
from worldincontext.providers.unhcr import ASYLUM, PROTECTED, REFUGEES, UnhcrProvider
from worldincontext.providers.wikidata_memberships import (
    MEMBER,
    MILITARY,
    WikidataMembershipsProvider,
)
from worldincontext.providers.world_bank_aid import AID, WorldBankAidProvider
from worldincontext.sources import declare_source
from worldincontext.territories import KIND, find_country


@dataclass(frozen=True)
class LinkKind:
    """See ``django_links.models.Kind``. These words are only a start: an administrator can
    change them."""

    code: str
    theme: str
    name: str
    reverse_name: str
    description: str
    position: int
    unit: str = ""
    keeps_each_last: bool = False


#: For the media and the fortunes: who owns a newspaper often owns other companies.
OWNERSHIP = LinkKind(
    OWNS,
    "Médias",
    "Possède",
    "Appartient à",
    "Tout ou partie, d'après la source : la part est donnée quand elle est connue.",
    60,
)


class LinkPipeline(Pipeline):
    """Links of one source, attached to the territories of the map."""

    kinds: tuple[LinkKind, ...]
    #: What a reader must know to understand this source.
    note = ""
    needs = ("natural-earth",)
    after: tuple[str, ...] = ("cliopatria",)  # It knows the countries of the past.

    def facts(self, records, dataset):
        ends = {}
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            for partner in (record.origin, record.destination):
                if partner in ends:
                    continue
                if partner.scheme in OFF_THE_MAP:
                    ends[partner] = End(partner.scheme, partner.code, partner.label)
                    continue
                found = find_country(partner.code, partner.scheme)
                ends[partner] = _territory(found[0]) if len(found) == 1 else None
                if len(found) != 1:
                    yield Rejection(
                        f"country/{partner.code}",
                        f"{len(found)} territories have the code {partner.code} "
                        f"({partner.label}): its links are set aside.",
                    )
            origin, destination = ends[record.origin], ends[record.destination]
            # Two parts of a country of the map can be linked in the source.
            if origin and destination and origin != destination:
                yield Fact(
                    record.key,
                    LinkFact(
                        kind=record.kind,
                        origin=origin,
                        destination=destination,
                        valid=record.valid,
                        value=record.value,
                        code=record.code,
                        title=record.title,
                        evidence=record.evidence,
                        published_on=record.published_on,
                    ),
                )

    def get_sink(self):
        return LinkLoader(self.code)

    def prepare(self):
        for kind in self.kinds:
            values = dict(vars(kind))
            # Never overwritten: an administrator can change these words.
            Kind.objects.get_or_create(code=values.pop("code"), defaults=values)
        declare_source(self)


def _territory(key):
    # The label of the source can be the one of a former regime.
    return End(KIND, key, Territory.objects.get(pk=key).label)


class Memberships(LinkPipeline):
    code = "wikidata-memberships"
    name = "Alliances et organisations de pays (Wikidata)"
    provider = WikidataMembershipsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        LinkKind(
            MILITARY,
            "Alliances",
            "Alliances militaires",
            "Membres",
            "Des pays qui ont promis de se défendre ensemble.",
            10,
        ),
        LinkKind(
            MEMBER,
            "Alliances",
            "Organisations",
            "Membres",
            "Des pays réunis pour la politique, l'économie ou la culture.",
            11,
        ),
    )
    note = (
        "Une trentaine de grandes alliances et organisations, d'après une encyclopédie écrite par "
        "des bénévoles. La date d'entrée manque parfois. Les accords entre deux pays n'y sont pas."
    )

    def facts(self, records, dataset):
        """A country and its former regime are one territory, that Wikidata lists twice."""
        seen = set()
        for fact in super().facts(records, dataset):
            if isinstance(fact, Fact):
                link = (fact.payload.origin, fact.payload.destination, fact.payload.valid)
                if link in seen:
                    continue
                seen.add(link)
            yield fact


class Aid(LinkPipeline):
    code = "world-bank-aid"
    name = "Aide au développement entre pays (Banque mondiale)"
    provider = WorldBankAidProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        LinkKind(
            AID,
            "Aide",
            "Aide donnée",
            "Aide reçue",
            "Dons et prêts avantageux pour le développement, moins les remboursements de l'année.",
            30,
            "USD",
        ),
    )
    note = (
        "En dollars de l'année. Seuls les pays donateurs du comité d'aide de l'OCDE sont comptés : "
        "ni la Chine, ni la Turquie, ni les pays du Golfe. L'aide versée à la Banque mondiale ou à "
        "l'ONU n'y est pas. Un chiffre négatif veut dire que les remboursements ont dépassé l'aide."
    )


class Sanctions(LinkPipeline):
    code = "eu-sanctions"
    name = "Sanctions de l'Union européenne et de l'ONU"
    provider = EuSanctionsProvider()
    refresh_every = timedelta(days=7)
    keep_files = 1
    kinds = (
        LinkKind(
            SANCTIONS,
            "Sanctions",
            "Sanctions prises",
            "Sanctions liées à ce pays",
            "Elles visent souvent des personnes ou des sociétés précises, pas tous les habitants.",
            20,
        ),
    )
    note = (
        "Seulement les sanctions encore en vigueur à la dernière mise à jour : celles qui ont été "
        "levées n'y sont pas, ni celles d'un seul pays, comme les États-Unis. L'année de début est "
        "celle du plus ancien texte cité par la source."
    )


class Trade(LinkPipeline):
    code = "cepii-trade"
    name = "Commerce et ventes d'armes entre pays (CEPII)"
    provider = BaciProvider()
    refresh_every = None  # The edition is chosen in the provider.
    keep_files = 1
    max_duration = timedelta(hours=3)
    kinds = (
        LinkKind(
            EXPORTS,
            "Commerce",
            "Exportations",
            "Importations",
            "Les marchandises vendues, sans les services comme le tourisme ou la banque.",
            40,
            "USD",
        ),
        LinkKind(
            ARMS,
            "Commerce",
            "Armes exportées",
            "Armes importées",
            "Armes, munitions et véhicules blindés, armes de chasse comprises. Les avions et les "
            "navires de guerre n'y sont pas.",
            41,
            "USD",
        ),
    )
    note = (
        "En dollars de l'année. Le CEPII rapproche ce que déclarent la douane du vendeur et celle "
        "de l'acheteur. Une vente d'armes gardée secrète n'y est pas. Les échanges de moins de "
        "10 000 dollars par an ne sont pas gardés."
    )


class Migrants(LinkPipeline):
    code = "un-migrants"
    name = "Migrants par pays d'origine et de résidence (ONU)"
    provider = UnitedNationsMigrantsProvider()
    refresh_every = None  # The edition is chosen in the provider.
    kinds = (
        LinkKind(
            MIGRANTS,
            "Migrations",
            "Partis vivre dans un autre pays",
            "Venus d'un autre pays",
            "Des personnes qui vivent hors de leur pays de naissance, quelle que soit l'année du "
            "départ.",
            50,
            "person",
        ),
    )
    note = (
        "Des estimations au 1er juillet, tous les cinq ans depuis 1990, puis en 2024. Là où le "
        "lieu de naissance est inconnu, c'est la nationalité qui compte."
    )


class Refugees(LinkPipeline):
    code = "unhcr-refugees"
    name = "Réfugiés et demandeurs d'asile (HCR)"
    provider = UnhcrProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    max_duration = timedelta(hours=1)
    kinds = (
        LinkKind(
            REFUGEES,
            "Migrations",
            "Réfugiés partis de ce pays",
            "Réfugiés accueillis",
            "Des personnes protégées parce qu'elles sont en danger dans leur pays.",
            51,
            "person",
        ),
        LinkKind(
            ASYLUM,
            "Migrations",
            "Demandeurs d'asile partis de ce pays",
            "Demandeurs d'asile accueillis",
            "Des personnes qui attendent une réponse à leur demande de protection.",
            52,
            "person",
        ),
        LinkKind(
            PROTECTED,
            "Migrations",
            "Autres personnes à protéger parties de ce pays",
            "Autres personnes à protéger accueillies",
            "Des personnes qui ont besoin de protection sans être reconnues comme réfugiées. "
            "Surtout des Vénézuéliens.",
            53,
            "person",
        ),
    )
    note = (
        "Au 31 décembre. Les Palestiniens aidés par l'UNRWA n'y sont pas, ni les personnes "
        "déplacées dans leur propre pays. Les très petits nombres sont arrondis par le HCR pour "
        "que personne ne soit reconnu."
    )


class Visitors(LinkPipeline):
    code = "eurostat-visitors"
    name = "Touristes en Europe par pays d'origine (Eurostat)"
    provider = EurostatVisitorsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        LinkKind(
            VISITORS,
            "Voyages",
            "Partis en voyage dans un autre pays",
            "Touristes venus d'un autre pays",
            "Des personnes qui dorment à l'hôtel, au camping ou dans un autre hébergement pour "
            "touristes.",
            54,
            "person",
        ),
    )
    note = (
        "Seulement les voyages vers une trentaine de pays d'Europe. Une personne est comptée de "
        "nouveau à chaque hébergement où elle dort. Les nuits chez des proches et les logements "
        "loués entre particuliers n'y sont pas."
    )
