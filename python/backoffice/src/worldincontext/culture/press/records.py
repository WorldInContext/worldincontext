"""The links between the media, their owners and their countries."""

from worldincontext.links.records import OWNS

__all__ = ["OWNS", "PUBLISHES"]

#: From a country to a media. From an owner to what it owns, a media or another owner: ``OWNS``.
PUBLISHES = "publishes-media"
