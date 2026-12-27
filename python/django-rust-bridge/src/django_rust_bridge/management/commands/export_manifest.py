import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS

from django_rust_bridge.manifest import ManifestError, build_manifest


class Command(BaseCommand):
    help = "Write manifest.json next to a catalog of queries, from the models it reads."

    def add_arguments(self, parser):
        parser.add_argument("catalog", type=Path, help="Path of catalog.toml.")
        parser.add_argument(
            "--check",
            action="store_true",
            help="Write nothing; fail if the file is not up to date.",
        )
        parser.add_argument("--database", default=DEFAULT_DB_ALIAS)

    def handle(self, *, catalog, check, database, **options):
        try:
            manifest = build_manifest(catalog, using=database)
        except (OSError, ValueError, ManifestError) as error:
            raise CommandError(error) from error
        path = catalog.with_name("manifest.json")
        content = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
        if not check:
            path.write_text(content, encoding="utf-8")
            self.stdout.write(f"Wrote {path}")
        elif not path.exists() or path.read_text(encoding="utf-8") != content:
            raise CommandError(f"{path} is not up to date: run export_manifest without --check.")
