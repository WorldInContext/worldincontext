"""Write down all that readers can find, at the end of every batch of imports."""

from collections import defaultdict
from hashlib import blake2b

from data_bridge import Fact, compare
from django.db import connection
from django.db.backends.postgresql.psycopg_any import Jsonb
from django_data_bridge import Pipeline

from worldincontext.geography.borders.setup import REFERENCE
from worldincontext.search.collect import NAME_LENGTH, collect

_COLUMNS = (
    "kind", "key", "nature", "name", "detail", "translations", "spellings", "weight",
    "first_day", "last_day",
)  # fmt: skip
_LIST = ", ".join(_COLUMNS)
_VALUES = ", ".join(_COLUMNS[2:])
_OLD = ", ".join(f"search_entry.{name}" for name in _COLUMNS[2:])
_NEW = ", ".join(f"excluded.{name}" for name in _COLUMNS[2:])
# Only the names above are put in these queries.
_CREATE = f"CREATE TEMPORARY TABLE search_found AS SELECT {_LIST} FROM search_entry LIMIT 0"  # nosec B608
_WRITE = f"""
    INSERT INTO search_entry ({_LIST})
    SELECT {_LIST} FROM pg_temp.search_found WHERE kind = ANY(%s)
    ON CONFLICT (kind, key) DO UPDATE SET ({_VALUES}) = ROW ({_NEW})
    WHERE ({_OLD}) IS DISTINCT FROM ({_NEW})
"""  # nosec B608


def _row(found):
    return (
        found.kind,
        found.key,
        found.nature,
        found.name[:NAME_LENGTH],
        found.detail[:NAME_LENGTH],
        {language: list(said) for language, said in sorted(found.translations.items())},
        found.spellings,
        found.weight,
        found.first_day,
        found.last_day,
    )


class SearchSink:
    """Replaces the kinds that changed, from the temporary table that ``facts`` filled."""

    def apply(self, changes, targets):
        changed = [*changes.created, *changes.updated]
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM search_entry AS entry
                WHERE entry.kind = ANY(%s)
                  AND NOT EXISTS (
                    SELECT FROM pg_temp.search_found AS found
                    WHERE found.kind = entry.kind AND found.key = entry.key
                  )
                """,
                [[*changed, *changes.withdrawn]],
            )
            # The same rows are not written again: they would only make the table larger.
            cursor.execute(_WRITE, [changed])
            cursor.execute("DROP TABLE pg_temp.search_found")
        return {kind: kind for kind in changed}, {}


class Search(Pipeline):
    code = "search"
    name = "Recherche générale (calculée)"
    follows_everything = True
    revision = 2
    # A kind is one fact: nothing else can be withdrawn.
    max_withdrawn_share = 1
    # Before the first import, there is nothing to find.
    may_be_empty = True
    #: The map of the countries.
    reference = REFERENCE

    def facts(self, records, dataset):
        """One fact for each kind, with the digest of its rows, whatever their order.

        The rows wait in a temporary table: one fact each would take more room than the search.
        """
        digests, seen = defaultdict(int), set()
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE IF EXISTS pg_temp.search_found")
            cursor.execute(_CREATE)
        # Another cursor of this connection reads the rows while they are copied: keep them first.
        rows = []
        for found in collect(self.reference):
            row = _row(found)
            if not found.spellings or (found.kind, found.key) in seen:
                continue
            seen.add((found.kind, found.key))
            digests[found.kind] ^= int.from_bytes(blake2b(repr(row).encode()).digest())
            rows.append(row)
        with (
            connection.cursor() as cursor,
            cursor.copy(f"COPY pg_temp.search_found ({_LIST}) FROM STDIN") as copy,
        ):
            for row in rows:
                copy.write_row([Jsonb(one) if isinstance(one, dict) else one for one in row])
        for kind, digest in digests.items():
            yield Fact(kind, f"{digest:x}")

    def get_sink(self):
        return SearchSink()


def record_search(reference):
    """Write what another map shows here and now, for the demonstration."""
    pipeline = Search()
    pipeline.reference = reference
    pipeline.get_sink().apply(compare({}, pipeline.facts((), None)), {})
