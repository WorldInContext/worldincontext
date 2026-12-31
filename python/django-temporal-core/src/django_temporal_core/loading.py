"""Record facts from an external source, and revise them when the source changes.

``VersionLoader`` is the base of sinks for django-data-bridge, but it only relies on the shape of
what they receive, so this package does not depend on it.
"""

from functools import cached_property

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction

from .exceptions import TemporalError
from .models import Source, VersionedRecord

BATCH = 500
REVISED = "Revised by hand since the last import: left as it is."
#: What one bad fact can raise. It must not stop the others.
ERRORS = (DatabaseError, TemporalError, ValidationError, TypeError, ValueError)


def explain(error):
    """The text of an error, or of a reason that is already one."""
    return "; ".join(getattr(error, "messages", None) or [str(error).strip()])


def by_halves(rows, write, errors=ERRORS):
    """Write ``rows``, pairs of a key and an object, and yield them with the error, if any.

    A batch that fails is halved until the culprits are alone.
    """
    if not rows:
        return
    try:
        with transaction.atomic():
            write([row for _, row in rows])
    except errors as error:
        if len(rows) == 1:
            yield rows, error
            return
        middle = len(rows) // 2
        yield from by_halves(rows[:middle], write, errors)
        yield from by_halves(rows[middle:], write, errors)
        return
    yield rows, None


class VersionLoader:
    """Writes the facts of a source as versions of ``model``.

    A subclass gives ``model`` and ``version()``, and often ``prepare()``.
    """

    model: type[VersionedRecord]
    #: What ``version()`` can raise for a bad fact. A database error there stops the import.
    errors: tuple[type[Exception], ...] = (TemporalError, ValidationError, TypeError, ValueError)

    def __init__(self, source: str):
        self.source = source

    @cached_property
    def source_id(self):
        """The row of ``Source`` with this code, for the models that refer to it."""
        return Source.objects.values_list("pk", flat=True).get(code=self.source)

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        #: ``former`` holds the versions that were closed, to restore one if its successor fails.
        self.written, self.failures, self.former = {}, {}, {}
        facts = {**changes.created, **changes.updated}
        self.prepare(facts)
        replaced = {key: targets[key] for key in [*changes.updated, *changes.withdrawn]}
        self.close_targets(replaced)
        self.add({key: fact for key, fact in facts.items() if key not in self.failures})
        return self.written, self.failures

    def prepare(self, facts):
        """Read or create what the facts, by key, refer to."""

    def version(self, fact):
        """The version of ``model`` that records ``fact``, not saved."""
        raise NotImplementedError

    def target(self, version):
        """The text that finds ``version`` again."""
        return str(version.pk)

    def close_targets(self, targets):
        """Close the versions of ``targets``, by key: they are replaced or withdrawn."""
        self.close(self.model.objects.all(), {int(target): key for key, target in targets.items()})

    def close(self, versions, keys):
        """Close those of ``versions`` whose primary key is in ``keys``, which gives their key."""
        pks = list(keys)
        for start in range(0, len(pks), BATCH):
            batch = pks[start : start + BATCH]
            found = versions.in_bulk(batch)
            for pk in batch:
                version = found.get(pk)
                if version is None or version.known_to is not None:
                    self.failures[keys[pk]] = REVISED
                    continue
                version.retract()
                self.former[keys[pk]] = version

    def add(self, facts):
        rows = []
        for key, fact in facts.items():
            try:
                rows.append((key, self.version(fact)))
            except self.errors as error:
                self.fail(key, error)
        self.insert(rows)

    def insert(self, rows):
        """Save ``rows``, pairs of a key and a version. They are all of the same model."""
        for key, version in rows:
            if key in self.former:
                version.record_id = self.former[key].record_id
        for start in range(0, len(rows), BATCH):
            batch = rows[start : start + BATCH]
            write = type(batch[0][1]).objects.bulk_create
            for part, error in by_halves(batch, write, (DatabaseError, *self.errors)):
                for key, version in part:
                    if error:
                        self.fail(key, error)
                    else:
                        self.written[key] = self.target(version)

    def fail(self, key, reason):
        self.failures[key] = explain(reason)
        if key in self.former:
            # What was recorded stays true until something can replace it.
            closed = self.former[key]
            restored = closed._derive(closed.valid, {"published_on": closed.published_on})
            restored.save()
            self.written[key] = self.target(restored)
