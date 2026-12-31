import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS

from django_rust_bridge.manifest import ManifestError, build_manifest
from django_rust_bridge.queries import HEADER, build_sql


class Command(BaseCommand):
    help = (
        "Write manifest.json next to a catalog of queries, from the models it reads, "
        "and the SQL of the queries that a manager describes."
    )

    def add_arguments(self, parser):
        parser.add_argument("catalog", type=Path, help="Path of catalog.toml.")
        parser.add_argument(
            "--check",
            action="store_true",
            help="Write nothing; fail if a file is not up to date.",
        )
        parser.add_argument("--database", default=DEFAULT_DB_ALIAS)

    def handle(self, *, catalog, check, database, **options):
        try:
            manifest = build_manifest(catalog, using=database)
            files = build_sql(catalog, using=database)
        except (OSError, ValueError, ManifestError) as error:
            raise CommandError(error) from error
        for path in files:
            if path.exists() and not path.read_text(encoding="utf-8").startswith(HEADER):
                raise CommandError(f"{path} was not written by this command: move it first.")
        files[catalog.with_name("manifest.json")] = (
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
        )
        for path, content in files.items():
            if not check:
                path.write_text(content, encoding="utf-8")
                self.stdout.write(f"Wrote {path}")
            elif not path.exists() or path.read_text(encoding="utf-8") != content:
                raise CommandError(
                    f"{path} is not up to date: run export_manifest without --check."
                )
