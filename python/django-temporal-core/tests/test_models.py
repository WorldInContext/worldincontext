from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from time import sleep

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, models, transaction
from django.test.utils import isolate_apps
from django.utils import timezone
from pricing.models import Price, Product, Sales

from django_temporal_core import (
    ConflictingVersionError,
    ImmutableHistoryError,
    PartialDate,
    StaleVersionError,
    TemporalRange,
)
from django_temporal_core.models import KnowledgeClock, VersionedRecord

# Knowledge time is the transaction time, so each step needs its own transaction.
pytestmark = pytest.mark.django_db(transaction=True)

SINCE_2020 = TemporalRange(date(2020, 1, 1), PartialDate.open())


@pytest.fixture
def price():
    product = Product.objects.create(name="Notebook")
    return Price.objects.create(product=product, amount=Decimal(2), valid=SINCE_2020)


def amounts(valid_at, known_at=None):
    return sorted(int(p.amount) for p in Price.objects.as_of(valid_at, known_at))


def test_create_reads_back(price):
    stored = Price.objects.get()
    assert stored.valid == SINCE_2020
    assert stored.known_to is None
    assert stored.known_from == price.known_from


def test_correct_keeps_previous_knowledge(price):
    before = timezone.now()
    corrected = price.correct(amount=Decimal(3))
    assert corrected.record_id == price.record_id
    assert corrected.product == price.product
    assert price.known_to == corrected.known_from
    assert amounts(date(2020, 1, 1)) == [3]
    assert amounts(date(2020, 1, 1), before) == [2]


def test_correct_can_replace_a_relation_and_drops_publication_date(price):
    dated = price.correct(published_on=date(2020, 2, 1))
    other = Product.objects.create(name="Pen")
    corrected = dated.correct(product=other)
    assert corrected.product == other
    assert corrected.published_on is None


def test_change_splits_validity(price):
    before = timezone.now()
    successor = price.change(on=date(2024, 3, 1), amount=Decimal(3))
    assert successor.record_id == price.record_id
    assert amounts(date(2024, 2, 29)) == [2]
    assert amounts(date(2024, 3, 1)) == [3]
    assert amounts(date(2024, 3, 1), before) == [2]


def test_change_on_an_uncertain_date(price):
    price.change(on=PartialDate.year(2024), amount=Decimal(3))
    during, after = date(2024, 6, 1), date(2025, 1, 1)
    versions = Price.objects.as_of(during).with_certainty(during)
    assert [v.certainly_valid for v in versions] == [False, False]
    assert Price.objects.as_of(after).with_certainty(after).get().certainly_valid


@pytest.mark.parametrize("on", [PartialDate.open(), PartialDate.unknown(), date(2019, 1, 1)])
def test_change_rejects_impossible_dates(price, on):
    with pytest.raises(ValueError):
        price.change(on=on, amount=Decimal(3))
    assert Price.objects.count() == 1


def test_retract(price):
    before = timezone.now()
    price.retract()
    assert amounts(date(2020, 1, 1)) == []
    assert amounts(date(2020, 1, 1), before) == [2]


def test_stale_version_cannot_be_revised(price):
    stale = Price.objects.get()
    price.correct(amount=Decimal(3))
    with pytest.raises(StaleVersionError):
        stale.correct(amount=Decimal(4))
    assert amounts(date(2020, 1, 1)) == [3]


def test_instants_increase_even_if_the_clock_goes_back(price):
    future = timezone.now() + timedelta(hours=1)
    KnowledgeClock.objects.update(last_instant=future)
    corrected = price.correct(amount=Decimal(3))
    assert corrected.known_from == price.known_to > future


def test_a_failed_revision_leaves_everything_as_it_was(price):
    later = price.change(on=date(2024, 1, 1), amount=Decimal(3))
    first = Price.objects.as_of(date(2020, 1, 1)).get()
    with pytest.raises(ConflictingVersionError, match="pricing_price_no_conflict"):
        first.correct(valid=SINCE_2020)
    assert first.known_to is None
    assert amounts(date(2020, 1, 1)) == [2]
    later.retract()
    first.correct(valid=SINCE_2020)
    assert amounts(date(2024, 1, 1)) == [2]


def test_a_refused_version_can_be_fixed_and_saved(price):
    rival = Price(record_id=price.record_id, product=price.product, amount=3, valid=SINCE_2020)
    with pytest.raises(ConflictingVersionError):
        rival.save()
    rival.valid = TemporalRange(date(2010, 1, 1), date(2020, 1, 1))
    rival.save()
    assert amounts(date(2019, 1, 1)) == [3]


def test_bulk_create_applies_the_same_rules(price):
    def version(start, end):
        return Price(
            record_id=price.record_id,
            product=price.product,
            amount=3,
            valid=TemporalRange(date(start, 1, 1), date(end, 1, 1)),
        )

    assert Price.objects.bulk_create([]) == []
    good = [version(2000, 2005), version(2005, 2010)]
    Price.objects.bulk_create(good)
    assert good[0].known_from == good[1].known_from
    for rows in ([version(2012, 2015), version(2014, 2016)], [version(2012, 2021)]):
        with pytest.raises(ConflictingVersionError):
            Price.objects.bulk_create(rows)
        assert rows[0].known_from is None
        assert rows[0].pk is None and rows[0]._state.adding
    assert Price.objects.count() == 3


@pytest.mark.skipif(
    not connection.features.has_select_for_update, reason="SQLite allows one writer at a time"
)
def test_concurrent_writers_cannot_create_a_conflict(price):
    price.retract()
    if connection.vendor != "mysql":  # MySQL may report a deadlock there.
        KnowledgeClock.objects.all().delete()  # Also race on the creation of the clock.
    barrier = Barrier(4)

    def write(_):
        try:
            with transaction.atomic():
                barrier.wait(timeout=10)
                Price.objects.create(
                    record_id=price.record_id,
                    product_id=price.product_id,
                    amount=3,
                    valid=SINCE_2020,
                )
                sleep(0.1)
            return "recorded"
        except ConflictingVersionError:
            return "refused"
        finally:
            connection.close()

    with ThreadPoolExecutor(4) as pool:
        outcomes = sorted(pool.map(write, range(4)))
    assert outcomes == ["recorded", "refused", "refused", "refused"]


def test_revisions_in_one_transaction_never_become_visible(price):
    with transaction.atomic():
        intermediate = price.correct(amount=Decimal(3))
        intermediate.correct(amount=Decimal(4))
    intermediate.refresh_from_db()
    assert amounts(date(2020, 1, 1)) == [4]
    assert amounts(date(2020, 1, 1), intermediate.known_from) == [4]


def test_history_cannot_be_overwritten(price):
    price.amount = Decimal(9)
    copy = Price(id=price.id, product=price.product, amount=9, valid=SINCE_2020)
    forged = Price(
        product=price.product,
        amount=9,
        valid=SINCE_2020,
        known_from=datetime(2000, 1, 1, tzinfo=UTC),
    )
    for operation in (
        price.save,
        price.delete,
        forged.save,
        Price.objects.all().delete,
        lambda: Price.objects.update(amount=9),
        lambda: Price.objects.bulk_update([price], ["amount"]),
        lambda: Price.objects.bulk_create(
            [copy], update_conflicts=True, update_fields=["amount"], unique_fields=["id"]
        ),
        lambda: Price.objects.bulk_create([copy], ignore_conflicts=True),
    ):
        with pytest.raises(ImmutableHistoryError):
            operation()
    with pytest.raises(IntegrityError):
        copy.save()
    assert Price.objects.get().amount == 2


@pytest.mark.parametrize("name", ["known_from", "record_id", "id", "pk", "valid_from_earliest"])
def test_managed_fields_cannot_be_changed(price, name):
    with pytest.raises(TypeError):
        price.correct(**{name: None})


def test_conflicting_versions_are_refused(price):
    rival = Price(
        record_id=price.record_id, product=price.product, amount=Decimal(3), valid=SINCE_2020
    )
    with pytest.raises(ValidationError):
        rival.full_clean()
    with pytest.raises(IntegrityError):
        rival.save()


@pytest.mark.parametrize(
    ("start", "end", "conflicts"),
    [
        (date(2010, 1, 1), date(2020, 1, 1), False),
        (date(2010, 1, 1), date(2020, 1, 2), True),
        (PartialDate.open(), PartialDate.open(), True),
        (PartialDate.open(), PartialDate.year(2020), False),
        (PartialDate.unknown(), PartialDate.open(), False),
        (date(2021, 1, 1), PartialDate.unknown(), False),
        (PartialDate.year(2021), date(2021, 6, 1), False),
        (PartialDate.year(2021), date(2022, 1, 1), True),
    ],
)
def test_only_certain_overlaps_conflict(price, start, end, conflicts):
    version = Price(
        record_id=price.record_id,
        product=price.product,
        amount=3,
        valid=TemporalRange(start, end),
    )
    # Forms and inserts use two implementations of the rule: they must agree.
    if conflicts:
        with pytest.raises(ValidationError):
            version.validate_constraints()
        with pytest.raises(ConflictingVersionError):
            version.save()
    else:
        version.validate_constraints()
        version.save()


@pytest.mark.parametrize(
    "period",
    [
        TemporalRange.whole_year(2020),
        SINCE_2020,
        TemporalRange(PartialDate.open(), PartialDate.unknown()),
    ],
)
def test_one_figure_per_period(price, period):
    def sales(valid):
        return Sales(product=price.product, units=1, valid=valid)

    first = sales(period)
    first.save()
    sales(TemporalRange(date(2020, 1, 1), date(2020, 4, 1))).save()
    with pytest.raises(ValidationError):
        sales(period).validate_constraints()
    with pytest.raises(ConflictingVersionError, match="one_per_period"):
        sales(period).save()
    Sales(units=1, valid=period).validate_constraints()  # No product, nothing to compare.
    first.validate_constraints()
    first.retract()
    sales(period).save()


def test_contradictory_records_can_coexist(price):
    Price.objects.create(product=price.product, amount=Decimal(3), valid=SINCE_2020)
    assert amounts(date(2020, 1, 1)) == [2, 3]


@pytest.mark.parametrize(
    "columns",
    [
        {"valid_to_precision": "day"},
        {"valid_to_precision": "week"},
        {"valid_from_precision": "open"},
        {"valid_from_latest": date(2020, 2, 1)},
        {"valid_from_latest": None},
        {
            "valid_to_precision": "day",
            "valid_to_earliest": date(2020, 1, 1),
            "valid_to_latest": date(2020, 1, 1),
        },
    ],
)
def test_database_refuses_inconsistent_bounds(price, columns):
    with pytest.raises(IntegrityError):
        models.QuerySet(Price).update(**columns)


@pytest.mark.parametrize(
    ("valid_at", "known_at"),
    [
        (datetime(2020, 1, 1, tzinfo=UTC), None),
        ("2020-01-01", None),
        (date(2020, 1, 1), datetime(2020, 1, 1)),
        (date(2020, 1, 1), date(2020, 1, 1)),
    ],
)
def test_as_of_refuses_ambiguous_instants(valid_at, known_at):
    with pytest.raises(TypeError):
        Price.objects.as_of(valid_at, known_at)


@isolate_apps("pricing")
def test_check_reports_lost_constraints():
    class Unprotected(VersionedRecord):
        class Meta:
            app_label = "pricing"

    assert "temporal_core.E001" in [error.id for error in Unprotected.check()]
    assert Price.check() == []


def test_example_migrations_are_complete():
    call_command("makemigrations", check=True, dry_run=True, verbosity=0)


def test_demo_runs(capsys):
    call_command("demo")
    assert "2.50" in capsys.readouterr().out
