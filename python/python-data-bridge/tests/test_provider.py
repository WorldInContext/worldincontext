import pytest

from data_bridge import DataProvider


class TinyProvider(DataProvider):
    name = "tiny"
    display_name = "Tiny"
    license = "CC0"
    dataset_version = "1"
    dataset_url = "https://example.org/tiny.json"
    dataset_sha256 = "abc"


def test_a_provider_describes_its_dataset():
    dataset = TinyProvider().call_service("describe")
    assert (dataset.version, dataset.license, dataset.sha256) == ("1", "CC0", "abc")


def test_a_mirror_drops_the_built_in_checksum(monkeypatch):
    monkeypatch.setenv("DATA_BRIDGE_TINY_URL", "https://mirror.example.org/tiny.json")
    dataset = TinyProvider().describe()
    assert (dataset.url, dataset.sha256) == ("https://mirror.example.org/tiny.json", "")
    assert TinyProvider(config={"url": "x", "sha256": "def"}).describe().sha256 == "def"


def test_reading_is_up_to_each_provider(tmp_path):
    with pytest.raises(NotImplementedError):
        TinyProvider().read(tmp_path)


def test_a_provider_names_the_settings_that_it_misses(monkeypatch):
    monkeypatch.setattr(TinyProvider, "required_settings", ("TINY_KEY",))
    monkeypatch.setenv("TINY_KEY", " ")
    assert TinyProvider().get_missing_settings() == ["TINY_KEY"]
    monkeypatch.setenv("TINY_KEY", "x")
    assert TinyProvider().get_missing_settings() == []
