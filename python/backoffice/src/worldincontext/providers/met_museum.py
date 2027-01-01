"""The highlights of the Metropolitan Museum of Art of New York."""

from concurrent.futures import ThreadPoolExecutor
from html import unescape

from data_bridge import track

from .museum_works import MuseumWorksProvider, Work, answer, years

_API = "https://collectionapi.metmuseum.org/public/collection"
_PAGE = 500
#: Far under the 80 requests by second that the museum allows.
_AT_ONCE = 4
_FIFTH_AVENUE = ("40.779437", "-73.963244")
_CLOISTERS = ("40.864862", "-73.931727")
_ITEM = "https://www.wikidata.org/wiki/"
#: Those who made the work, and not those who sold it or are shown in it.
_NOT_AUTHORS = {
    "Publisher", "Dealer", "Subject", "Sitter", "Former owner", "Patron", "Person in Photograph",
}  # fmt: skip
_KEPT = (
    "title", "objectName", "culture", "country", "medium", "objectDate", "objectBeginDate",
    "objectEndDate", "department", "GalleryNumber", "objectURL",
)  # fmt: skip


class MetMuseumProvider(MuseumWorksProvider):
    name = "met_museum"
    display_name = "Metropolitan Museum of Art, œuvres phares"
    site_url = "https://www.metmuseum.org/art/collection"
    documentation_url = "https://metmuseum.github.io/"
    publisher = "Metropolitan Museum of Art"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_url = f"{_API}/v1/objects"
    citation = "The Metropolitan Museum of Art, www.metmuseum.org, CC0 1.0"
    number_property = "P3634"
    prefix = "met"

    def collect(self, session, wikidata):
        numbers, total = set(), 1
        for start in range(0, 10_000, _PAGE):
            if start >= total:
                break
            page = answer(
                session, f"{_API}/v1.1/search", isHighlight="true", q="*", offset=start, limit=_PAGE
            )
            total = page["total"]
            numbers.update(page["objectIDs"] or ())
        works = {}
        ordered = sorted(numbers)
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            found = pool.map(lambda one: answer(session, f"{_API}/v1/objects/{one}"), ordered)
            for number, one in zip(track(ordered, len(ordered)), found, strict=True):
                if one is None:
                    continue
                works[str(number)] = {name: one.get(name) or "" for name in _KEPT} | {
                    "artists": [
                        [
                            (artist["constituentWikidata_URL"] or "").removeprefix(_ITEM),
                            unescape(artist["name"]),
                        ]
                        for artist in one.get("constituents") or ()
                        if artist["role"] not in _NOT_AUTHORS
                        and not artist["name"].startswith("Unidentified")
                    ]
                }
        return works

    def work(self, number, kept, artists):
        made, valid = years(
            kept["objectBeginDate"] or 0,
            kept["objectEndDate"] or 0,
            kept["objectDate"],
        )
        at_cloisters = kept["department"] == "The Cloisters"
        museum = "The Met Cloisters" if at_cloisters else "Metropolitan Museum of Art"
        room = f"salle {kept['GalleryNumber']}, " if kept["GalleryNumber"] else ""
        return Work(
            title=kept["title"] or kept["objectName"],
            url=kept["objectURL"],
            authors=tuple(code for code, _ in kept["artists"] if code),
            names=tuple(name for code, name in kept["artists"] if not code),
            description=". ".join(
                filter(None, (kept["medium"], kept["culture"] or kept["country"]))
            ),
            made=made,
            valid=valid,
            location=f"{room}{museum}, New York",
            point=_CLOISTERS if at_cloisters else _FIFTH_AVENUE,
        )
