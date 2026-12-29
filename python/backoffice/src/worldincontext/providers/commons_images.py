"""Small versions of the images of Wikimedia Commons, with their authors and licences."""

import hashlib
import html
import json
import re
import time
from base64 import b64decode, b64encode
from datetime import timedelta
from itertools import batched

import requests
from data_bridge import DataProvider, DownloadError, Fact, Rejection
from django_geography_core.loading import EmblemImageFact
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from .wikidata import WikidataProvider, _is_busy

_API = "https://commons.wikimedia.org/w/api.php"
#: The most files that one request can ask for.
_BATCH = 50
#: One of the widths that Wikimedia keeps ready: any other is refused or slow.
_WIDTH = 250
#: Images refused one after the other before leaving the rest to the next run.
_FAILURES = 5
_ASKED = "LicenseShortName|License|LicenseUrl|Artist|Attribution|Restrictions|NonFree"
_MEDIA_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
#: Commons accepts nothing else, but a file can be mislabelled, or about to be deleted.
_FREE = re.compile(
    r"cc0|cc[- ]by(?!.*-n[cd]\b)|pd\b|public domain|gfdl|fal\b|attribution|copyrighted free use"
    r"|no restrictions|ogl|licence ouverte|etalab|dl-de|apache|mit\b|bsd|l?gpl|agpl|odbl",
    re.I,
)
_HIDDEN = re.compile(r"<(\w+)[^>]*display:\s*none[^>]*>.*?</\1>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


class CommonsImagesProvider(DataProvider):
    """Identify yourself with ``DATA_BRIDGE_WIKIDATA_USER_AGENT``: others wait much longer."""

    name = "commons_images"
    display_name = "Wikimedia Commons, images"
    site_url = "https://commons.wikimedia.org/"
    documentation_url = (
        "https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia"
    )
    publisher = "Wikimedia Commons"
    license = "One for each image"
    license_url = "https://commons.wikimedia.org/wiki/Commons:Licensing"
    dataset_version = "live"
    dataset_url = _API
    citation = "Wikimedia Commons, https://commons.wikimedia.org/"

    #: Wikimedia slows down whoever asks for much: a run stops there, and the next one goes on.
    budget = timedelta(minutes=30)

    def fetch(self, dataset, path, *, files=(), known=None):
        """``files`` are titles, the most useful first.

        ``known`` gives the checksum, the media type and the content of those already here.
        """
        known, found, failures = known or {}, {}, 0
        deadline = time.monotonic() + self.budget.total_seconds()
        with requests.Session() as session:
            agent = WikidataProvider()._get_config_or_env("user_agent")
            session.headers["User-Agent"] = agent or "python-data-bridge"
            for batch in batched(dict.fromkeys(files), _BATCH):
                if time.monotonic() > deadline:
                    found |= {file: {"is_late": True} for file in batch}
                    continue
                for file, about in self._describe(session, batch).items():
                    found[file] = about
                    if not _is_usable(about):
                        continue
                    if file in known and known[file][0] == about["checksum"]:
                        _, about["media_type"], content = known[file]
                    elif time.monotonic() > deadline or failures == _FAILURES:
                        found[file] = {"is_late": True}
                        continue
                    else:
                        try:
                            about["media_type"], content = self._download(session, about["url"])
                        except DownloadError:
                            # What is already downloaded must not be lost.
                            failures += 1
                            found[file] = {"is_late": True}
                            continue
                        failures = 0
                    about["content"] = b64encode(content).decode()
        content = json.dumps(found, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _get(self, session, url, **options):
        try:
            response = call_with_rate_limit(
                lambda: session.get(url, timeout=60, **options),
                attempts=8,
                max_wait=300,
                default_wait=30,
                limited=_is_busy,
            )
            if response.status_code != 404:
                response.raise_for_status()
        except (requests.RequestException, RateLimitError) as error:
            raise DownloadError(f"{url}: {error}") from error
        return response

    def _describe(self, session, files):
        """What Commons says of each file. Nothing for one that it does not have."""
        titles = {f"File:{file}": file for file in files}
        query = {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "maxlag": 5,
            "redirects": 1,
            "prop": "imageinfo",
            "iiprop": "url|sha1|extmetadata",
            "iiurlwidth": _WIDTH,
            "iiextmetadatafilter": _ASKED,
            "titles": "|".join(titles),
        }
        try:
            answer = self._get(session, _API, params=query).json()
        except ValueError as error:
            raise DownloadError(f"{_API}: {error}") from error
        if "query" not in answer:
            raise DownloadError(f"{_API}: {answer.get('error', answer)}")
        pages = {page["title"]: page for page in answer["query"]["pages"]}
        # A file can have moved, and its title be written in another way.
        moved = {
            step["from"]: step["to"]
            for name in ("normalized", "redirects")
            for step in answer["query"].get(name, ())
        }
        found = {}
        for title, file in titles.items():
            for _ in range(3):
                title = moved.get(title, title)
            info = pages.get(title, {}).get("imageinfo")
            found[file] = _about(info[0]) if info else {}
        return found

    def _download(self, session, url):
        # A server that refuses goes on refusing whoever stays connected to it.
        response = self._get(session, url, headers={"Connection": "close"})
        return response.headers.get("Content-Type", "").partition(";")[0], response.content

    def read(self, path):
        found, late = json.loads(path.read_bytes()), 0
        for file, about in found.items():
            if about.get("is_late"):
                late += 1
                # The key of the image itself: the one already here is kept.
                yield Rejection(file, "Still to download: the next run goes on.")
            # Another key than the image: one already here must go.
            elif not about:
                yield Rejection(f"missing/{file}", "Wikimedia Commons does not have this file.")
            elif not _is_usable(about):
                yield Rejection(
                    f"license/{file}", f"Its licence is not known to be free: {about['license']!r}."
                )
            elif about["media_type"] not in _MEDIA_TYPES:
                yield Rejection(f"type/{file}", f"This is not an image: {about['media_type']!r}.")
            else:
                yield Fact(
                    file,
                    EmblemImageFact(
                        key=file,
                        content=b64decode(about["content"]),
                        **{
                            name: about[name]
                            for name in (
                                *("media_type", "checksum", "author", "license"),
                                *("license_url", "page_url", "restrictions"),
                            )
                        },
                    ),
                )


def _about(info):
    said = {name: str(entry["value"]) for name, entry in info.get("extmetadata", {}).items()}
    license_url = said.get("LicenseUrl", "")
    return {
        "url": info.get("thumburl") or info["url"],
        "checksum": info["sha1"],
        "page_url": info["descriptionurl"],
        "author": _text(said.get("Attribution") or said.get("Artist", ""))[:500],
        "license": _text(said.get("LicenseShortName", ""))[:200],
        "license_url": license_url if re.match(r"https?://", license_url) else "",
        "restrictions": said.get("Restrictions", "")[:200],
        "is_free": not said.get("NonFree")
        and any(_FREE.match(said.get(name, "")) for name in ("License", "LicenseShortName")),
    }


def _is_usable(about):
    return bool(about) and about["is_free"] and bool(about["license"])


def _text(markup):
    """What a reader sees of a piece of HTML, on one line."""
    text = " ".join(html.unescape(_TAG.sub(" ", _HIDDEN.sub("", markup))).split())
    return re.sub(r" (?=[,.;)])", "", text)  # Left by a tag before a comma.
