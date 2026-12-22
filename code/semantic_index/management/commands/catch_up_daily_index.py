from django.core.management.base import BaseCommand

from semantic_index.daily_update import (
    catch_up_until,
    default_daily_log_path,
    pending_daily_days,
    read_daily_index_log,
)


class Command(BaseCommand):
    help = (
        "Index, in date order, every day from the first logged day up to yesterday that has "
        "no successful run. Use --list to show the pending days without running anything."
    )
    stealth_options = ("transport", "embedding_model", "qdrant_client")

    def add_arguments(self, parser):
        parser.add_argument(
            "--until",
            type=str,
            default=None,
            help=(
                "Last day to catch up (YYYY-MM-DD). Defaults to yesterday in America/Sao_Paulo; "
                "later dates are refused."
            ),
        )
        parser.add_argument(
            "--list",
            action="store_true",
            help="Only list the pending days and exit.",
        )

    def handle(self, *args, **options):
        until = catch_up_until(options.get("until"))
        log_path = default_daily_log_path()
        if options.get("list"):
            self._list_pending(log_path, until)
            return

    def _list_pending(self, log_path, until) -> None:
        if not read_daily_index_log(log_path, last=0):
            self.stdout.write("No daily index runs recorded yet; nothing to catch up.")
            return
        pending = pending_daily_days(log_path, until=until)
        if not pending:
            self.stdout.write(f"No pending days up to {until.isoformat()}.")
            return
        for day, status in pending:
            self.stdout.write(f"{day.isoformat()}  last run: {status or 'none'}")
