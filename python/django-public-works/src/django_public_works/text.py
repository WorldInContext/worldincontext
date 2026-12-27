"""Compare titles the way a reader does: "Création d'un rond-point" has "rond point"."""

import re
import unicodedata

from django.db import models

_SEPARATORS = re.compile(r"[\W_]+")


def searchable(text: str) -> str:
    """Lower case, without accents nor punctuation, words separated by one space.

    Other languages must give the same result: see contracts/public-works/v1/searchable.json.
    """
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return _SEPARATORS.sub(" ", plain).strip()


class SearchableField(models.TextField):
    """The searchable form of the field ``of``, computed whenever the row is written."""

    def __init__(self, *args, of="", **kwargs):
        self.of = of
        kwargs |= {"editable": False, "blank": True}
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        return name, path, args, kwargs | {"of": self.of}

    def pre_save(self, model_instance, add):
        value = searchable(getattr(model_instance, self.of))
        setattr(model_instance, self.attname, value)
        return value
