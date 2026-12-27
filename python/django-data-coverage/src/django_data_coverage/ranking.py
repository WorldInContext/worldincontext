"""Which source to believe first, for a type of data and a subject."""

from dataclasses import dataclass

from .models import Authority, Role, SourceRule

_AUTHORITIES = {authority: place for place, authority in enumerate(Authority)}


@dataclass(frozen=True)
class RankedSource:
    """A dataset at its place. Without a rule, it has no authority and comes last."""

    code: str
    role: Role
    authority: Authority | None = None

    @property
    def is_official(self) -> bool:
        return self.authority == Authority.OFFICIAL


class SourceRanking:
    """The rules of a domain, read once to rank the sources of any number of subjects."""

    def __init__(self, domain, subject_kind, *, using=None):
        rows = SourceRule.objects.using(using).filter(domain=domain, subject_kind=subject_kind)
        self._rules = {
            (rule.subject_key, rule.dataset.code): rule for rule in rows.select_related("dataset")
        }

    def rank(self, subject_key, codes) -> list[RankedSource]:
        """Order the datasets ``codes``, which must be those that have data on the subject.

        The first one is the reference, even if it is not official: check ``is_official``
        before calling it so.
        """
        rules = {
            code: self._rules.get((subject_key, code)) or self._rules.get(("", code))
            for code in codes
        }

        def place(code):
            rule = rules[code]
            if rule is None:
                return (True, 0, 0, code)
            return (False, rule.position, _AUTHORITIES[rule.authority], code)

        return [
            RankedSource(
                code,
                Role.REFERENCE
                if index == 0
                else Role(rules[code].support)
                if rules[code]
                else Role.ENRICHMENT,
                Authority(rules[code].authority) if rules[code] else None,
            )
            for index, code in enumerate(sorted(rules, key=place))
        ]
