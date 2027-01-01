"""The essentials of the Art Institute of Chicago."""

import time

from .museum_works import MuseumWorksProvider, Work, answer, years

_API = "https://api.artic.edu/api/v1/artworks"
_PAGE = 100
_KEPT = (
    "title", "artist_ids", "artist_titles", "date_start", "date_end", "date_display",
    "place_of_origin", "medium_display", "gallery_title",
)  # fmt: skip


class ArtInstituteProvider(MuseumWorksProvider):
    name = "art_institute"
    display_name = "Art Institute of Chicago, œuvres phares"
    site_url = "https://www.artic.edu/collection"
    documentation_url = "https://api.artic.edu/docs/"
    publisher = "Art Institute of Chicago"
    license_url = "https://www.artic.edu/terms"
    dataset_url = _API
    citation = "Art Institute of Chicago, www.artic.edu, CC0 1.0"
    number_property = "P4610"
    artist_property = "P6295"
    prefix = "artic"

    def collect(self, session, wikidata):
        works, page, pages = {}, 0, 1
        while page < pages:
            if page:
                time.sleep(1)  # As the museum asks.
            page += 1
            found = answer(
                session,
                f"{_API}/search",
                **{"query[term][is_boosted]": "true"},
                limit=_PAGE,
                page=page,
                fields=",".join(("id", *_KEPT)),
            )
            pages = found["pagination"]["total_pages"]
            works |= {str(one["id"]): {name: one[name] for name in _KEPT} for one in found["data"]}
        return works

    def artists(self, kept):
        return [str(number) for number in kept["artist_ids"] or ()]

    def work(self, number, kept, artists):
        made, valid = years(
            kept["date_start"] or 0,
            kept["date_end"] or 0,
            kept["date_display"] or "",
        )
        room = (
            (kept["gallery_title"] or "").replace("Gallery", "salle").replace("Galleries", "salles")
        )
        named = list(zip(self.artists(kept), kept["artist_titles"] or (), strict=False))
        return Work(
            title=kept["title"] or "",
            url=f"https://www.artic.edu/artworks/{number}",
            authors=tuple(artists[artist] for artist, _ in named if artist in artists),
            names=tuple(name for artist, name in named if artist not in artists),
            description=". ".join(
                filter(None, (kept["medium_display"], kept["place_of_origin"]))
            ).replace("\n", " "),
            made=made,
            valid=valid,
            location=", ".join(filter(None, (room, "Art Institute of Chicago", "Chicago"))),
            point=("41.879585", "-87.623713"),
        )
