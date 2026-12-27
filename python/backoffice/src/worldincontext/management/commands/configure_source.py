import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from worldincontext.configured.models import FigureSource


class Command(BaseCommand):
    help = "Create or replace the sources without code described in JSON files."

    def add_arguments(self, parser):
        parser.add_argument("paths", nargs="+", type=Path)
        parser.add_argument(
            "--activate", action="store_true", help="Without trying them first in the admin."
        )

    def handle(self, paths, activate, **options):
        for path in paths:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                source = FigureSource.load(data, activate=activate)
            except (OSError, TypeError, ValueError, ValidationError) as error:
                reason = "; ".join(getattr(error, "messages", None) or [str(error)])
                raise CommandError(f"{path}: {reason}") from None
            state = "active" if source.is_active else "to try, then activate in the admin"
            self.stdout.write(f"{source.api.code}: {state}")
