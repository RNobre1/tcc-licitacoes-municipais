import json

from django.core.management.base import BaseCommand

from semantic_index.daily_update import (
    format_daily_log_entry,
    parse_target_date,
    read_daily_index_log,
    resolve_daily_log_path,
)


class Command(BaseCommand):
    help = "Display recorded nightly runs from the daily index update log."

    def add_arguments(self, parser):
        parser.add_argument(
            "--log-file",
            type=str,
            default=None,
            help=(
                "Optional path for the nightly JSONL run log "
                "(must be outside the repository; default: "
                "~/.local/state/preparatory-phase-support/daily_index_runs.jsonl)."
            ),
        )
        parser.add_argument(
            "--date",
            type=str,
            default=None,
            help="Filter recorded runs by target date (YYYY-MM-DD).",
        )
        parser.add_argument(
            "--last",
            type=int,
            default=1,
            help="Number of recent matching entries to show (default: 1; 0 shows all).",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Output matching entries as JSON.",
        )

    def handle(self, *args, **options):
        log_path = resolve_daily_log_path(options.get("log_file"))
        target_date = (
            parse_target_date(options["date"]).isoformat() if options.get("date") else None
        )
        entries = read_daily_index_log(
            log_path,
            target_date=target_date,
            last=int(options["last"]),
            warn=self.stderr.write,
        )
        if not entries:
            if options.get("json"):
                self.stdout.write("[]")
            else:
                self.stdout.write(f"No daily index runs recorded in {log_path}.")
            return

        if options.get("json"):
            self.stdout.write(json.dumps(entries, indent=2, ensure_ascii=False))
            return

        formatted = "\n\n".join(format_daily_log_entry(entry) for entry in entries)
        self.stdout.write(formatted)
