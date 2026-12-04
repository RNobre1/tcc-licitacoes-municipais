"""Management command to export distinct public item descriptions."""

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.export import export_public_descriptions


class Command(BaseCommand):
    help = "Export distinct public item descriptions sorted by C collation to a gzip JSONL file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            type=str,
            required=True,
            help="Destination path for the gzip JSONL export file.",
        )
        parser.add_argument(
            "--overwrite",
            action="store_true",
            help="Overwrite the destination file if it already exists.",
        )

    def handle(self, *args, **options):
        output_path = options["output"]
        overwrite = bool(options.get("overwrite"))
        try:
            export_public_descriptions(
                output_path,
                overwrite=overwrite,
                progress_fn=self.stdout.write,
            )
        except FileExistsError as exc:
            raise CommandError(str(exc)) from exc
