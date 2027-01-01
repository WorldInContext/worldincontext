"""The admin in English, which is the default, and in French."""

from datetime import UTC, datetime

import pytest
from django.contrib import admin
from django.urls import reverse
from django.utils import timezone, translation

#: The packages of this repository. The others have their own translations, or none.
OURS = (
    "django_data_bridge",
    "django_data_coverage",
    "django_elections",
    "django_events",
    "django_geography_core",
    "django_heritage",
    "django_indicators",
    "django_infrastructures",
    "django_links",
    "django_mandates",
    "django_parliament",
    "django_public_works",
    "django_rust_bridge",
    "django_temporal_core",
    "worldincontext",
)


@pytest.fixture(autouse=True)
def _english_again():
    """The language of the last page would stay for the tests that follow."""
    yield
    translation.deactivate()


def _index(client, **headers):
    return client.get(reverse("admin:index"), headers=headers)


@pytest.mark.parametrize(
    "asked, expected",
    [(None, "en"), ("de-DE,de", "en"), ("en-GB,en", "en"), ("fr-FR,fr;q=0.9,en;q=0.8", "fr")],
)
def test_the_browser_chooses_and_english_is_the_default(admin_client, asked, expected):
    response = _index(admin_client, **({"accept-language": asked} if asked else {}))
    assert response.headers["Content-Language"] == expected
    assert ("Imports de données" in response.text) == (expected == "fr")
    assert ("Data imports" in response.text) == (expected == "en")


def test_the_choice_of_the_language_comes_before_that_of_the_browser(admin_client):
    page = _index(admin_client, **{"accept-language": "fr"})
    assert '<button type="submit" lang="en"' in page.text
    back = reverse("admin:index")
    answer = admin_client.post(reverse("set_language"), {"language": "en", "next": back})
    assert (answer.status_code, answer.url) == (302, back)
    page = _index(admin_client, **{"accept-language": "fr"})
    assert page.headers["Content-Language"] == "en"
    assert '<button type="submit" lang="fr"' in page.text


@pytest.mark.parametrize("language", ["en", "fr"])
def test_every_list_and_form_opens(admin_client, rf, admin_user, language):
    request = rf.get("/")
    request.user = admin_user
    for model, model_admin in admin.site._registry.items():
        if not model.__module__.startswith(OURS):
            continue
        name = f"admin:{model._meta.app_label}_{model._meta.model_name}"
        pages = ["changelist", *(["add"] if model_admin.has_add_permission(request) else [])]
        for page in pages:
            answer = admin_client.get(
                reverse(f"{name}_{page}"), headers={"accept-language": language}
            )
            assert answer.status_code == 200, (name, page)
            with translation.override(language):
                assert str(model._meta.verbose_name_plural).lower() in answer.text.lower()


def test_the_admin_shows_the_hour_of_paris():
    # The day of a copy, of an import or of an alert is also that of Paris.
    evening = datetime(2026, 7, 1, 22, 30, tzinfo=UTC)
    assert timezone.localtime(evening).strftime("%d %H:%M") == "02 00:30"
