import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from roadworks.data import load_infrastructures

from django_infrastructures.models import Category, Infrastructure, Kind, Source

pytestmark = pytest.mark.django_db


def test_the_kind_says_what_can_be_drawn():
    load_infrastructures()
    road = Infrastructure.objects.get(name="A1")
    dam = Infrastructure.objects.get(name="Barrage du Lac")
    road.clean()
    road.shape, dam.shape = dam.shape, road.shape
    for wrong, words in ((road, "LineString"), (dam, "Point")):
        with pytest.raises(ValidationError, match=words):
            wrong.clean()


def test_the_demo_is_loaded_once(capsys):
    call_command("demo")
    call_command("demo")
    assert Infrastructure.objects.count() == 5
    assert "Centrale du Fleuve (Centrales électriques: Nucléaire)" in capsys.readouterr().out


def test_the_admin_pages_open(client):
    load_infrastructures()
    client.force_login(get_user_model().objects.create_superuser("chief", password="x"))
    for model in (Category, Infrastructure, Kind, Source):
        name = f"admin:django_infrastructures_{model._meta.model_name}"
        assert client.get(reverse(f"{name}_changelist"), {"q": "a"}).status_code == 200
        assert client.get(reverse(f"{name}_add")).status_code == 200
        page = reverse(f"{name}_change", args=[model.objects.first().pk])
        assert client.get(page).status_code == 200
