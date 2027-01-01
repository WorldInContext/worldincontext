"""Figures about the places of another import, such as the passengers of an airport."""

from dataclasses import replace

from data_bridge import Rejection
from django_infrastructures.models import Infrastructure

from .statistics import CountryStatistic


class PlaceFigures(CountryStatistic):
    """What is counted in airports, stations or museums: the infrastructures of another import.

    The key of a figure is the ``record_id`` of the infrastructure, the same in all its versions.
    """

    subject_kind = level = "infrastructure"
    after = ()
    #: Code of the source of the infrastructures, which has to be imported before.
    places: str

    @property
    def needs(self):
        return (self.places,)

    def get_places(self):
        """The ``record_id`` and the name of each infrastructure, by the code of the figures."""
        places = Infrastructure.objects.current().filter(source__code=self.places)
        return {
            code: (str(record), name[:200])
            for codes, record, name in places.values_list("code", "record_id", "name")
            for code in codes.split()
        }

    def facts(self, records, dataset):
        places, unknown = self.get_places(), {}
        for record in records:
            if isinstance(record, Rejection):
                yield record
            elif record.country in places:
                key, label = places[record.country]
                yield self.to_fact(replace(record, label=label), key)
            else:
                unknown[record.country] = record.label
        for code, label in unknown.items():
            yield Rejection(f"place/{code}", f"{label} is not among the places of {self.places}.")
