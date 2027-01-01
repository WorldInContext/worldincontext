"""The best known discoveries and works: they open with their code."""

from django_biographies.models import Creation

from worldincontext.biographies import best_told
from worldincontext.search.collect import Found

#: A work comes after the city that gave it its name, if it is a large one.
_LEAST, _MOST = 300, 640
#: More authors would hide the date.
_AUTHORS = 2


def collect(reference):
    for code, creation in best_told(Creation, "creation").items():
        names = [author["name"] for author in creation.authors[:_AUTHORS]]
        who = ", ".join(names) or creation.description
        yield Found(
            kind="creation",
            key=code,
            nature=creation.domain,
            name=creation.name,
            detail=" · ".join(filter(None, (who, creation.made))),
            weight=min(_MOST, _LEAST + creation.renown),
        )
