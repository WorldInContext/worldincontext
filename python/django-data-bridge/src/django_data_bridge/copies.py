"""A file that someone got from a source by hand, for when the source cannot be reached."""

import hashlib
import tempfile
from pathlib import Path

from data_bridge import DataProvider
from django import forms
from django.contrib.admin.widgets import AdminDateWidget
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.html import format_html

from .engine import keep_file


def _not_in_the_future(day):
    if day > timezone.localdate():
        raise ValidationError("This day has not come yet.")


class _CopyForm(forms.Form):
    provider: DataProvider
    file = forms.FileField()
    copied_on = forms.DateField(
        label="Copy of",
        initial=timezone.localdate,
        widget=AdminDateWidget,
        validators=[_not_in_the_future],
        help_text="The day when the file was taken from the source. Readers see it.",
    )

    def keep(self):
        """Keep the file, or return the reason why it cannot be the right one."""
        provider = self.provider
        dataset, digest = provider.describe(), hashlib.sha256()
        with tempfile.TemporaryDirectory(prefix="data-bridge-") as folder:
            path = Path(folder) / "data"
            with path.open("wb") as copy:
                for chunk in self.cleaned_data["file"].chunks():
                    digest.update(chunk)
                    copy.write(chunk)
            sha256 = digest.hexdigest()
            if dataset.sha256 and sha256 != dataset.sha256.lower():
                return f"This is another file: expected SHA-256 {dataset.sha256}, found {sha256}."
            try:
                provider.check(dataset, path)
                # The first record is enough to refuse a page of the site saved by mistake.
                if next(iter(provider.read(path)), None) is None:
                    return "There is nothing in this file."
            except Exception as error:  # Each provider fails in its own way.
                return f"This file cannot be read: {type(error).__name__}: {error}"
            keep_file(provider, dataset, path, sha256, copied_on=self.cleaned_data["copied_on"])
        return None


def copy_form(provider):
    """A form class that says which file is expected, and under which license."""
    dataset = provider.describe()
    help_text = format_html(
        "The file exactly as {} gives it: {}. If the import puts several files together, take "
        "the one that another installation keeps, in its snapshots. License: {}.",
        dataset.publisher or provider.name,
        dataset.url or "no address",
        dataset.license or "unknown, check that you may keep a copy",
    )
    fields = {"provider": provider, "file": forms.FileField(help_text=help_text)}
    return type("CopyForm", (_CopyForm,), fields)
