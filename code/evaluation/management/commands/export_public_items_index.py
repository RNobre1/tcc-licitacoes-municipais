"""Management command to export the PublicItem index mapped to battery descriptions."""

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.export import (
    DEFAULT_DESCRIPTIONS_PATH,
    DEFAULT_ITEMS_INDEX_PATH,
    export_public_items_index,
)


class Command(BaseCommand):
    help = "Export PublicItem metadata mapped to description_index in descriptions.jsonl.gz."

    def add_arguments(self, parser):
        parser.add_argument(
            "--descriptions",
            type=str,
            default=str(DEFAULT_DESCRIPTIONS_PATH),
            help="Input descriptions gzip JSONL path (with sibling .manifest.json).",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=str(DEFAULT_ITEMS_INDEX_PATH),
            help="Destination path for items.npz (plus .manifest.json).",
        )
        parser.add_argument(
            "--overwrite",
            action="store_true",
            help="Overwrite the destination file if it already exists.",
        )
        parser.add_argument(
            "--sample-size",
            type=int,
            default=1000,
            help="Deterministic sample size to cross-check against descriptions gzip and DB.",
        )

    def handle(self, *args, **options):
        try:
            export_public_items_index(
                options["output"],
                descriptions_path=options["descriptions"],
                overwrite=bool(options.get("overwrite")),
                sample_size=int(options["sample_size"]),
                progress_fn=self.stdout.write,
            )
        except (FileExistsError, FileNotFoundError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
