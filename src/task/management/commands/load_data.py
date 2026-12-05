"""Trigger processing of the charge point data source.

    python manage.py load_data
    python manage.py load_data --file data/integrated.json
"""

from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from src.task.ingestion import IngestionError, ingest


class Command(BaseCommand):
    help = "Load the integrated operators file into the database."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--file",
            default=str(settings.DATA_FILE),
            help=(
                "Path to the JSON document to process "
                f"(default: {settings.DATA_FILE})."
            ),
        )

    def handle(self, *args: Any, **options: Any) -> None:
        path = Path(options["file"])
        try:
            ingest(path)
        except IngestionError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(self.style.SUCCESS(f"Processed {path}"))
