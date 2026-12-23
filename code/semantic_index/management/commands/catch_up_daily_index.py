import argparse

from django.core.management.base import BaseCommand, CommandError

from semantic_index.daily_update import (
    CATCH_UP_CONCURRENCY,
    CATCH_UP_MAX_CONSECUTIVE_FATAL_DAYS,
    CATCH_UP_RATE_LIMIT,
    DEFAULT_REQUEST_TIMEOUT,
    CatchUpResult,
    StopFlag,
    add_pacing_arguments,
    catch_up_until,
    daily_index_lock,
    default_daily_log_path,
    interrupt_exit_code,
    pending_daily_days,
    read_daily_index_log,
    run_catch_up,
    stop_on_signals,
)


def _max_days_arg(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive whole number of days") from exc
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive whole number of days")
    return value


class Command(BaseCommand):
    help = (
        "Index every day from the first logged day up to yesterday that has no successful run, "
        "one daily run per day. Days that never ran come first, in date order; then the days to "
        "retry (failed or with partial failures), the one tried longest ago first. A run counts "
        "as successful only when it started after its day ended. Use --list to show "
        "the pending days without running anything."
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
        parser.add_argument(
            "--max-days",
            type=_max_days_arg,
            default=None,
            help="Run at most this many pending days in this pass (default: all of them).",
        )
        add_pacing_arguments(
            parser, rate_limit=CATCH_UP_RATE_LIMIT, concurrency=CATCH_UP_CONCURRENCY
        )

    def handle(self, *args, **options):
        until = catch_up_until(options.get("until"))
        log_path = default_daily_log_path()
        if options.get("list"):
            self._list_pending(log_path, until)
            return

        stop = StopFlag()
        with daily_index_lock(), stop_on_signals(stop):
            result = run_catch_up(
                until=until,
                log_path=log_path,
                stop=stop,
                stdout_write=self._write,
                stderr_write=self._write_err,
                max_days=options.get("max_days"),
                transport=options.get("transport"),
                embedding_model=options.get("embedding_model"),
                qdrant_client=options.get("qdrant_client"),
                rate_limit=options.get("rate_limit", CATCH_UP_RATE_LIMIT),
                concurrency=options.get("concurrency", CATCH_UP_CONCURRENCY),
                request_timeout=options.get("request_timeout", DEFAULT_REQUEST_TIMEOUT),
            )
        self._finish(result, stop)

    def _write(self, message: str) -> None:
        self.stdout.write(message)
        self.stdout.flush()

    def _write_err(self, message: str) -> None:
        self.stderr.write(message)
        self.stderr.flush()

    def _finish(self, result: CatchUpResult, stop: StopFlag) -> None:
        if result.partial_days:
            self.stdout.write(
                "Days with partial failures (listed in the log): " + ", ".join(result.partial_days)
            )
        if result.interrupted:
            self.stdout.write(
                "Catch-up stopped before the next day. Run the same command again to resume."
            )
            raise SystemExit(interrupt_exit_code(stop))
        if result.gave_up:
            days = ", ".join(result.fatal_days)
            if all(stage == "fetch_publications" for stage in result.fatal_stages):
                raise CommandError(
                    "PNCP is unreachable: the publications list failed on "
                    f"{CATCH_UP_MAX_CONSECUTIVE_FATAL_DAYS} days in a row ({days}). "
                    "Run the same command later; it resumes with the days still pending."
                )
            raise CommandError(
                f"Catch-up stopped after {CATCH_UP_MAX_CONSECUTIVE_FATAL_DAYS} days in a row "
                f"failed ({days}). Fix the cause and run the same command again."
            )
        if result.partial_days:
            raise CommandError(
                "catch_up_daily_index finished with partial failures on "
                f"{', '.join(result.partial_days)}. The same command retries them."
            )
        self.stdout.write(f"Catch-up finished: {len(result.entries)} day(s) completed.")

    def _list_pending(self, log_path, until) -> None:
        if not read_daily_index_log(log_path, last=0, warn=self._write_err):
            self.stdout.write("No daily index runs recorded yet; nothing to catch up.")
            return
        pending = pending_daily_days(log_path, until=until, warn=self._write_err)
        if not pending:
            self.stdout.write(f"No pending days up to {until.isoformat()}.")
            return
        for day, status in pending:
            self.stdout.write(f"{day.isoformat()}  last run: {status or 'none'}")
