"""What every provider of office holders yields, whatever the format of its source."""

from dataclasses import dataclass
from datetime import date

from django_temporal_core import PartialDate

#: The head of whatever the place is: a government, a region or a town. See ``places.LEVELS``.
EXECUTIVE = "executive"


@dataclass(frozen=True, kw_only=True)
class OfficeRecord:
    """One person in one office of one place.

    Only what the office makes public belongs here: a provider must drop the birth date, the
    sex, the profession and the address of people before it even writes its file.
    """

    #: Identity of the term in the source, the same from one edition to the next.
    key: str
    #: The place, by its code in one of the schemes of ``TerritoryCode``.
    scheme: str
    code: str
    #: Name of the place, for the messages.
    label: str = ""
    #: ``EXECUTIVE`` or one of the keys of ``setup.ROLES``.
    role: str
    person: str
    given_name: str = ""
    family_name: str = ""
    #: Pairs of scheme and code: see ``setup.IDENTIFIER_SCHEMES``.
    codes: tuple[tuple[str, str], ...] = ()
    #: None if the source does not say.
    start: PartialDate | None
    #: First day out of office. None if the source gives none.
    end: PartialDate | None = None
    #: Whether the source says that the term ended, without saying when.
    has_ended: bool = False
    #: A day by which it was over in any case.
    ended_by: date | None = None
    #: What one person at a time holds inside a shared office, such as one ministry.
    seat: str = ""
    title: str = ""
    end_reason: str = ""
    evidence: str = ""
