import pytest
from council.data import load
from django.contrib import admin
from django.contrib.auth.models import Permission
from django.urls import reverse
from django_temporal_core.models import Source

from django_parliament import models
from django_parliament.apps import ParliamentConfig

pytestmark = pytest.mark.django_db
MODELS = [model for model in admin.site._registry if model._meta.app_label == ParliamentConfig.name]


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_every_list_and_page_opens(admin_client, model):
    load()
    name = f"admin:django_parliament_{model._meta.model_name}"
    assert admin_client.get(reverse(f"{name}_changelist"), {"q": "demo"}).status_code == 200
    row = model.objects.first()
    assert admin_client.get(reverse(f"{name}_change", args=[row.pk])).status_code == 200


def test_votes_cannot_be_typed_in(admin_client):
    load()
    assert admin_client.get(reverse("admin:django_parliament_vote_add")).status_code == 403
    ballot = models.Ballot.objects.first()
    url = reverse("admin:django_parliament_ballot_record_correction", args=[ballot.pk])
    assert admin_client.get(url).status_code == 403


def test_a_source_leads_to_what_it_says(client, django_user_model):
    load()
    source = Source.objects.get(code="demo-minutes")
    reader = django_user_model.objects.create_user("reader", is_staff=True)
    client.force_login(reader)
    page = reverse("admin:django_temporal_core_source_change", args=[source.pk])
    wanted = {name: Permission.objects.get(codename=f"view_{name}") for name in ("source", "text")}
    link = f"{reverse('admin:django_parliament_text_changelist')}?source__id__exact={source.pk}"
    reader.user_permissions.add(wanted["source"])
    assert link not in client.get(page).text
    reader.user_permissions.add(wanted["text"])
    assert link in client.get(page).text
    assert client.get(link).status_code == 200
    assert reverse("admin:django_parliament_ballot_changelist") not in client.get(page).text
