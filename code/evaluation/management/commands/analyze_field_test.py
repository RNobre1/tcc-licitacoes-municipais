"""Management command to describe the January field test log (C40).

The command only describes: points, geometric means per condition, their ratio and the
protocol deviations. It never writes titles, descriptions, prices or procurement identifiers.
System quotations given by ``procurement_id`` take their dates and item count from the price
bank; every other quotation takes them from the log.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.field_test_analysis import (
    PriceSurveyRecord,
    analyze_field_test,
    parse_fixes,
    parse_start_condition,
    parse_surveys,
    render_terminal_lines,
)
from evaluation.battery.timing_session_page import validate_repo_output_privacy
from evaluation.files import atomic_write_json, file_sha256
from pricing.models import PriceSurvey
from procurement.models import RequestedItem

LOG_FIELDS = frozenset({"surveys", "fixes"})


def _load_json(path: Path, label: str):
    if not path.is_file():
        raise CommandError(f"{label} does not exist: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CommandError(f"Invalid JSON in {label}") from exc


def _price_survey_record(procurement_id: int) -> PriceSurveyRecord | None:
    survey = (
        PriceSurvey.objects.filter(procurement_id=procurement_id)
        .values("started_at", "closed_at")
        .first()
    )
    if survey is None:
        return None
    item_count = RequestedItem.objects.filter(procurement_id=procurement_id).count()
    return PriceSurveyRecord(
        started_at=survey["started_at"],
        closed_at=survey["closed_at"],
        item_count=item_count,
    )


class Command(BaseCommand):
    help = "Describe the January field test quotations: points, geometric means and ratio."

    def add_arguments(self, parser):
        parser.add_argument("--log", type=str, required=True, help="Field test log JSON.")
        parser.add_argument(
            "--start",
            type=str,
            default=None,
            help="Draw file from draw_field_test_start; checks the first quotation's condition.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="JSON file to write. Without it, only the terminal table is printed.",
        )

    def handle(self, *args, **options):
        log_path = Path(options["log"])
        raw_log = _load_json(log_path, "field test log")
        if not isinstance(raw_log, dict):
            raise CommandError("field test log must be a JSON object")
        unknown = sorted(set(raw_log) - LOG_FIELDS)
        if unknown:
            raise CommandError(f"field test log has an unknown top-level field: {unknown[0]!r}")

        output = Path(options["output"]) if options["output"] else None
        start_condition = None
        start_sha256 = None
        try:
            if options["start"]:
                start_path = Path(options["start"])
                start_condition = parse_start_condition(_load_json(start_path, "draw file"))
                start_sha256 = file_sha256(start_path)
            surveys = parse_surveys(raw_log.get("surveys"), lookup=_price_survey_record)
            fixes = parse_fixes(
                raw_log.get("fixes", []),
                known_orders={survey.order for survey in surveys},
            )
            result = analyze_field_test(surveys, fixes=fixes, start_condition=start_condition)
            if output is not None:
                validate_repo_output_privacy(output, label="field test analysis")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        result["inputs"] = {
            "log_sha256": file_sha256(log_path),
            "start_sha256": start_sha256,
        }
        for line in render_terminal_lines(result):
            self.stdout.write(line)
        if output is not None:
            atomic_write_json(output, result)
            self.stdout.write(f"Written to {output}.")
