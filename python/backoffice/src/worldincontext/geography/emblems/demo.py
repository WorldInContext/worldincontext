"""The two blues of the French flag and made-up arms, drawn here in a few pixels."""

from base64 import b64decode
from datetime import date

from django_geography_core.models import EmblemImage, TerritoryEmblem
from django_temporal_core import PartialDate, TemporalRange

_SOURCE = "https://example.org/demonstration"
_IMAGES = {
    "demo-flag-1976": "iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNA"
    "AAAFUlEQVR42mNgCF3y////946mDHAWAGjUCrd39uTbAAAAAElFTkSuQmCC",
    "demo-flag-2020": "iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNA"
    "AAAFUlEQVR42mNgYJj4////hwz8DHAWAFg0CP2LjuVvAAAAAElFTkSuQmCC",
    "demo-arms": "iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNA"
    "AAAE0lEQVR42mNgYJj4/ywDkGSAswA6ZgXdkwB/cgAAAABJRU5ErkJggg==",
}


def load_emblems(territory):
    """A flag that changed on a day, and arms without dates."""
    for key, content in _IMAGES.items():
        EmblemImage.objects.create(
            key=key,
            content=b64decode(content),
            media_type="image/png",
            author="WorldInContext",
            license="CC0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            page_url=f"{_SOURCE}/{key}",
            restrictions="insignia" if "flag" in key else "",
        )
    change, now = date(2020, 7, 13), PartialDate.open()
    for image, kind, is_unofficial, valid in (
        ("demo-flag-1976", "flag", False, TemporalRange(date(1974, 5, 27), change)),
        ("demo-flag-2020", "flag", False, TemporalRange(change, now)),
        ("demo-arms", "coat-of-arms", True, TemporalRange(PartialDate.unknown(), now)),
    ):
        TerritoryEmblem.objects.create(
            territory=territory,
            kind=kind,
            image=image,
            is_unofficial=is_unofficial,
            valid=valid,
            source=_SOURCE,
        )
