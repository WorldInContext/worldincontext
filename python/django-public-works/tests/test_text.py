import json
from pathlib import Path

import pytest

from django_public_works.text import searchable

CASES = Path(__file__).parents[3] / "contracts" / "public-works" / "v1" / "searchable.json"


@pytest.mark.parametrize("case", json.loads(CASES.read_text()), ids=lambda case: case["text"])
def test_the_cases_shared_with_other_languages(case):
    assert searchable(case["text"]) == case["searchable"]
    assert searchable(case["searchable"]) == case["searchable"]
