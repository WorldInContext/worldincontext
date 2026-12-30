"""What every provider of elections yields, whatever the format of its source."""

from dataclasses import dataclass
from datetime import date

from django_elections.loading import ChoiceFact

from worldincontext.society.population.records import ISO


@dataclass(frozen=True, kw_only=True)
class ElectionRecord:
    """An election, to give before its results."""

    code: str
    kind: str
    name: str
    held_on: date
    choices: tuple[ChoiceFact, ...]
    round: int | None = None
    question: str = ""
    note: str = ""
    #: The place that votes: its official code and the register of this code.
    place: str
    scheme: str = ISO


@dataclass(frozen=True, kw_only=True)
class ResultRecord:
    """The result of an election in the place that has an official code on that day."""

    election: str
    place: str
    scheme: str
    label: str
    votes: dict[str, int]
    # None for what the source does not give.
    registered: int | None = None
    voters: int | None = None
    blank: int | None = None
    spoiled: int | None = None
    expressed: int | None = None
    published_on: date | None = None


NUMBERS = ("registered", "voters", "blank", "spoiled", "expressed")


def add_up(results):
    """The numbers and the votes of several results together.

    A number is only known for all of them if each one has it.
    """
    totals, votes = {}, {}
    for name in NUMBERS:
        numbers = [getattr(result, name) for result in results]
        totals[name] = None if None in numbers else sum(numbers)
    for result in results:
        for choice, number in result.votes.items():
            votes[choice] = votes.get(choice, 0) + number
    return {**totals, "votes": votes}
