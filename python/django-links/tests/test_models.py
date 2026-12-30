import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from embassy.data import load_links

from django_links.models import Kind, Link, Party, Source

pytestmark = pytest.mark.django_db


def test_the_kind_says_if_there_is_a_value():
    load_links()
    sale = Link.objects.filter(kind__code="exports").first()
    member = Link.objects.filter(kind__code="membership").first()
    sale.value, member.value = None, 5
    for link, words in ((sale, "USD is needed"), (member, "no value")):
        with pytest.raises(ValidationError, match=words):
            link.clean()


def test_the_demo_is_loaded_once(capsys):
    call_command("demo")
    call_command("demo")
    assert Link.objects.count() == 6
    assert "Nord → Île: Vend à 2000" in capsys.readouterr().out


def test_the_admin_pages_open(client):
    load_links()
    client.force_login(get_user_model().objects.create_superuser("chief", password="x"))
    for model in (Kind, Link, Party, Source):
        name = f"admin:django_links_{model._meta.model_name}"
        assert client.get(reverse(f"{name}_changelist"), {"q": "a"}).status_code == 200
        assert client.get(reverse(f"{name}_add")).status_code == 200
        page = reverse(f"{name}_change", args=[model.objects.first().pk])
        assert client.get(page).status_code == 200
