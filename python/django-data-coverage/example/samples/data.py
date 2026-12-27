"""Sample coverage: a map where only France opens, and the sensors of a building."""

from datetime import UTC, date, datetime

from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset, Stage


def one_year(year):
    return {"valid_from": date(year, 1, 1), "valid_to": date(year + 1, 1, 1)}


def load_map():
    """The population of France is published for 1980 and 2020. That of Germany is announced."""
    CoveragePolicy.objects.create(
        domain="population", capability="open_profile", granularity="country"
    )
    dataset = Dataset.objects.create(code="population", name="Population", source="World Bank")
    territory = {"domain": "population", "subject_kind": "territory", "granularity": "country"}
    dataset.replace_coverage(
        [
            CoverageRecord(**territory, **period, subject_key=key, stage=stage)
            for key, stage in (("FRA", Stage.PUBLISHED), ("DEU", Stage.ANNOUNCED))
            for period in (one_year(1980), one_year(2020))
        ]
    )
    return dataset


def load_sensors():
    """Two thermometers: one stopped sending, the other has gaps."""
    CoveragePolicy.objects.create(domain="climate", capability="show_live")
    CoveragePolicy.objects.create(
        domain="climate", capability="show_history", accepts_partial=True, accepts_stale=True
    )
    dataset = Dataset.objects.create(code="building", name="Building sensors")
    sensor = {"domain": "climate", "subject_kind": "sensor", "stage": Stage.PUBLISHED}
    since = {"valid_from": date(2025, 1, 1)}
    dataset.replace_coverage(
        [
            CoverageRecord(
                **sensor, **since, subject_key="attic", expires_at=datetime(2026, 1, 1, tzinfo=UTC)
            ),
            CoverageRecord(**sensor, **since, subject_key="cellar", is_complete=False),
        ]
    )
    return dataset
