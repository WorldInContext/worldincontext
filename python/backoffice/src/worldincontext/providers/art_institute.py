"""The essentials of the Art Institute of Chicago."""

import json
import tarfile

import requests
from data_bridge import DownloadError
from urllib3.exceptions import HTTPError

from .museum_works import MuseumWorksProvider, Work, years

#: All the public data, that the museum writes again each week for those who want many works. Its
#: API is for the pages of a site, and can ask for a browser.
_FILE = "https://artic-api-data.s3.amazonaws.com/artic-api-data.tar.bz2"
_WORKS = "artic-api-data/json/artworks/"
_KEPT = (
    "title", "artist_ids", "artist_titles", "date_start", "date_end", "date_display",
    "place_of_origin", "medium_display", "gallery_title",
)  # fmt: skip


class ArtInstituteProvider(MuseumWorksProvider):
    name = "art_institute"
    display_name = "Art Institute of Chicago, œuvres phares"
    site_url = "https://www.artic.edu/collection"
    documentation_url = "https://api.artic.edu/docs/#data-dumps"
    publisher = "Art Institute of Chicago"
    license_url = "https://www.artic.edu/terms"
    dataset_url = _FILE
    citation = "Art Institute of Chicago, www.artic.edu, CC0 1.0"
    number_property = "P4610"
    artist_property = "P6295"
    prefix = "artic"

    def collect(self, session, wikidata):
        works = {}
        try:
            with session.get(_FILE, stream=True, timeout=120) as response:
                response.raise_for_status()
                # Nearly three gigabytes once unpacked: it is read on the way, and not kept.
                with tarfile.open(fileobj=response.raw, mode="r|bz2") as archive:
                    for member in archive:
                        if not (member.isfile() and member.name.startswith(_WORKS)):
                            continue
                        one = json.load(archive.extractfile(member))
                        if one["is_boosted"]:
                            works[str(one["id"])] = {name: one[name] for name in _KEPT}
        except (
            requests.RequestException, HTTPError, tarfile.TarError, EOFError, OSError, ValueError,
            KeyError,
        ) as error:  # fmt: skip
            raise DownloadError(f"{_FILE}: {error}") from error
        if not works:
            raise DownloadError(f"{_FILE}: no work is put forward.")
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
