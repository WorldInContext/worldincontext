"""Where power sits: parliaments, ministries, high courts, and the seats of public offices."""

from worldincontext.providers import wikidata_companies as companies
from worldincontext.providers.wikidata_companies import WikidataCompaniesProvider

#: Institutions searched, by class. The first that fits says what it is. Add a line for another.
_INSTITUTIONS = {
    "Q37002670": "unicameral parliament",
    "Q375928": "lower house",
    "Q637846": "upper house",
    "Q35749": "parliament",
    "Q11204": "legislature",
    "Q32766": "constitutional court",
    "Q190752": "supreme court",
    "Q6589202": "interior ministry",
    "Q20901295": "foreign affairs ministry",
    "Q896375": "federal ministry of Germany",
    "Q910252": "federal executive department of the United States",
    "Q99935030": "supreme federal authority of Germany",
    "Q192350": "ministry",
}
#: Offices searched, such as the presidency of a country: they sit in an official residence.
_OFFICES = {
    "Q48352": "head of state",
    "Q2285706": "head of government",
    "Q30461": "president",
    "Q889821": "governor",
    "Q17279032": "elective office",
    "Q294414": "public office",
    "Q4164871": "position",
}
_CLASS, _RESIDENCE, _LOCATION = "P31", "P263", "P276"
#: An article of Wikipedia that is only a list.
_LIST = "P31=Q13406463"
#: Left out: a religion, an office of the Catholic Church, then the kinds of offices that do not
#: govern. A spouse of a leader is one of them: their private life is not our subject.
_LEFT_OUT = (
    _LIST,
    "P140",
    "P31=Q138024519",
    *(f"P31={name}" for name in ("Q216353", "Q203184", "Q121998")),
    *(
        f"P279={name}"
        for name in (
            *("Q203184", "Q1196129", "Q5784340", "Q3477182"),  # Spouses.
            *("Q121998", "Q15726790", "Q7888495", "Q19359052"),  # Ambassadors.
            *("Q30057139", "Q29898189", "Q28796675"),
        )
    ),
)


class WikidataInstitutionsProvider(WikidataCompaniesProvider):
    """The seats of public institutions, with the former ones when Wikidata dates the move.

    An institution is read as a company is: it has names, a life and headquarters. Who holds an
    office is never read.
    """

    name = "wikidata_institutions"
    display_name = "Wikidata, institutions"

    #: Every one of them: a class never has so many.
    limit = 5000

    def queries(self):
        for name in _INSTITUTIONS:
            yield (f"haswbstatement:{_CLASS}={name} haswbstatement:{companies._SEAT}|{_LOCATION}")
        classes = "|".join(f"{_CLASS}={name}" for name in _OFFICES)
        yield " ".join(
            (
                f"haswbstatement:{classes} haswbstatement:{_RESIDENCE} haswbstatement:P1001",
                "haswbstatement:P279",  # Without its kind, nothing says that it governs.
                *(f"-haswbstatement:{statement}" for statement in _LEFT_OUT),
            )
        )

    def content_of(self, entity):
        found = super().content_of(entity)
        claims = found["claims"]
        read = companies._claims(entity, (_CLASS, _RESIDENCE, _LOCATION))
        seat = claims.get(companies._SEAT) or read.get(_RESIDENCE) or read.get(_LOCATION)
        if seat:
            claims[companies._SEAT] = seat
        order = [*_INSTITUTIONS, *_OFFICES]
        classes = [claim for claim in read.get(_CLASS, ()) if claim["value"] in order]
        classes.sort(key=lambda claim: order.index(claim["value"]))
        # What it is takes the place of the industry of a company.
        claims[companies._INDUSTRY] = classes[:1]
        return found
