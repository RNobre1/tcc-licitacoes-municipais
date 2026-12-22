"""Management command to register drawn R3 timing-session items into the system (Part D)."""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.numbers import is_thousands_only
from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import canonicalize_unit
from pricing.formatting import format_decimal
from procurement.forms import ProcurementForm, RequestedItemForm
from procurement.models import Procurement

PROCUREMENT_TITLE_PREFIX = "Sessão de tempo — "


def _label_sort_key(label: str) -> tuple[int, int, str]:
    match = re.fullmatch(r"Processo\s+(\d+)", label)
    if match:
        return (0, int(match.group(1)), label)
    return (1, 0, label)


def _format_quantity_for_form(raw_quantity: Any) -> str:
    """Convert numeric or report-string quantity to Brazilian decimal text for RequestedItemForm."""
    if raw_quantity is None or isinstance(raw_quantity, bool):
        return ""
    if isinstance(raw_quantity, Decimal):
        if not raw_quantity.is_finite():
            return str(raw_quantity)
        return format_decimal(raw_quantity)
    if isinstance(raw_quantity, int):
        return str(raw_quantity)
    if isinstance(raw_quantity, float):
        if not math.isfinite(raw_quantity):
            return str(raw_quantity)
        return format_decimal(Decimal(str(raw_quantity)))
    if isinstance(raw_quantity, str):
        text = raw_quantity.strip()
        if not text:
            return ""
        # Already Brazilian notation (explicit decimal comma): pass directly to RequestedItemForm.
        if "," in text:
            return text
        # Dot groups of three digits are thousands ("1.650" = 1650): the form reads them as-is.
        if is_thousands_only(text):
            return text
        # Any other dot is a decimal point ("12.5" -> "12,50").
        try:
            decimal_val = Decimal(text)
        except InvalidOperation:
            return text
        if not decimal_val.is_finite():
            return text
        return format_decimal(decimal_val)
    return str(raw_quantity)


def _format_form_errors(form: ProcurementForm | RequestedItemForm) -> str:
    parts: list[str] = []
    for field_name, errors in form.errors.items():
        joined = "; ".join(str(err) for err in errors)
        parts.append(f"{field_name}: {joined}")
    return " | ".join(parts)


def register_timing_session_items_from_file(
    input_path: Path | str,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate and atomically register all items from ``cadastro.json``."""
    resolved_path = Path(input_path).resolve()
    if not resolved_path.is_file():
        raise ValueError(f"Registration input file does not exist: {resolved_path}")

    try:
        raw_text = resolved_path.read_text(encoding="utf-8")
        # parse_float=Decimal prevents IEEE-754 float imprecision for JSON numeric literals.
        raw_entries = json.loads(raw_text, parse_float=Decimal)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON in registration input file: {resolved_path}") from exc

    if not isinstance(raw_entries, list) or not raw_entries:
        raise ValueError(f"Registration input must be a non-empty JSON list: {resolved_path}")

    grouped_entries: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    seen_keys: set[tuple[str, int]] = set()

    for idx, entry in enumerate(raw_entries):
        if not isinstance(entry, Mapping):
            raise ValueError(f"Registration entry {idx} must be a JSON object")

        raw_label = entry.get("procurement")
        if not isinstance(raw_label, str) or not raw_label.strip():
            raise ValueError(f"Registration entry {idx} missing non-empty 'procurement' label")
        label = raw_label.strip()

        raw_item_num = entry.get("item")
        if isinstance(raw_item_num, bool) or not isinstance(raw_item_num, int) or raw_item_num <= 0:
            raise ValueError(
                f"Registration entry {idx} ({label}) has invalid 'item' number: {raw_item_num!r}"
            )
        item_num = raw_item_num

        if (label, item_num) in seen_keys:
            raise ValueError(f"Duplicate item {item_num} in {label}")
        seen_keys.add((label, item_num))

        raw_short = entry.get("short_description")
        if raw_short is None:
            short_desc = ""
        elif isinstance(raw_short, str):
            short_desc = raw_short
        else:
            raise ValueError(f"Item {item_num} ({label}) has non-string 'short_description'")

        raw_desc = entry.get("description")
        if not isinstance(raw_desc, str):
            raise ValueError(f"Item {item_num} ({label}) missing string 'description'")

        # Resolve report unit strictly via ingestion/units.py without custom normalization.
        raw_spelling = entry.get("unit")
        if not isinstance(raw_spelling, str):
            raise ValueError(f"Item {item_num} ({label}) has unrecognized unit {raw_spelling!r}")
        resolved_unit_key = canonicalize_unit(raw_spelling).canonical_key
        if resolved_unit_key is None or resolved_unit_key not in UNIT_MANIFEST:
            raise ValueError(f"Item {item_num} ({label}) has unrecognized unit {raw_spelling!r}")

        pt_br_quantity = _format_quantity_for_form(entry.get("quantity"))

        item_form = RequestedItemForm(
            data={
                "short_description": short_desc,
                "description": raw_desc,
                "quantity": pt_br_quantity,
                "unit": resolved_unit_key,
                "requesting_department": "",
            }
        )
        if not item_form.is_valid():
            raise ValueError(
                f"Item {item_num} ({label}) failed RequestedItemForm validation: "
                f"{_format_form_errors(item_form)}"
            )

        grouped_entries.setdefault(label, []).append(
            (
                item_num,
                {
                    "short_description": short_desc,
                    "description": raw_desc,
                    "quantity": pt_br_quantity,
                    "unit": resolved_unit_key,
                    "requesting_department": "",
                },
            )
        )

    ordered_labels = sorted(grouped_entries, key=_label_sort_key)
    proc_plans: list[tuple[str, str, list[tuple[int, dict[str, Any]]]]] = []
    titles: list[str] = []

    for label in ordered_labels:
        title = f"{PROCUREMENT_TITLE_PREFIX}{label}"
        proc_form = ProcurementForm(data={"title": title})
        if not proc_form.is_valid():
            raise ValueError(
                f"Procurement {label!r} failed ProcurementForm validation: "
                f"{_format_form_errors(proc_form)}"
            )
        sorted_items = sorted(grouped_entries[label], key=lambda pair: pair[0])
        proc_plans.append((label, title, sorted_items))
        titles.append(title)

    with transaction.atomic():
        existing_titles = list(
            Procurement.objects.filter(title__in=titles)
            .order_by("title")
            .values_list("title", flat=True)
        )
        if existing_titles:
            raise ValueError(
                "Refusing registration because procurement title(s) already exist: "
                + ", ".join(existing_titles)
            )

        created_summary: list[dict[str, Any]] = []
        for label, title, sorted_items in proc_plans:
            proc_obj = None
            if not dry_run:
                proc_form = ProcurementForm(data={"title": title})
                if not proc_form.is_valid():
                    raise ValueError(
                        f"Procurement {label!r} failed validation: {_format_form_errors(proc_form)}"
                    )
                proc_obj = proc_form.save(commit=False)
                proc_obj.is_demo = False
                proc_obj.save()

            item_numbers: list[int] = []
            for item_num, form_payload in sorted_items:
                item_form = RequestedItemForm(data=form_payload)
                if not item_form.is_valid():
                    raise ValueError(
                        f"Item {item_num} ({label}) failed RequestedItemForm validation: "
                        f"{_format_form_errors(item_form)}"
                    )
                if not dry_run:
                    assert proc_obj is not None
                    requested_item = item_form.save(commit=False)
                    requested_item.procurement = proc_obj
                    requested_item.save()
                item_numbers.append(item_num)

            created_summary.append(
                {
                    "label": label,
                    "title": title,
                    "item_count": len(item_numbers),
                    "item_numbers": item_numbers,
                }
            )

    return {
        "dry_run": dry_run,
        "input_path": str(resolved_path),
        "procurements_count": len(created_summary),
        "items_count": sum(entry["item_count"] for entry in created_summary),
        "procurements": created_summary,
    }


class Command(BaseCommand):
    help = (
        "Validate and register all drawn R3 timing-session items from cadastro.json "
        "in a single transaction."
    )

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        default_input = str(Path(default_eval) / "sessao-tempo" / "cadastro.json")
        parser.add_argument(
            "input_file",
            nargs="?",
            type=str,
            default=None,
            help="Optional positional path to cadastro.json (alternative to --input).",
        )
        parser.add_argument(
            "--input",
            type=str,
            default=None,
            help=f"Path to cadastro.json (default: {default_input}).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate every procurement and item without writing to the database.",
        )
        parser.set_defaults(default_input=default_input)

    def handle(self, *args, **options):
        pos_input = options.get("input_file")
        opt_input = options.get("input")
        if pos_input and opt_input and Path(pos_input) != Path(opt_input):
            raise CommandError("Pass either positional input_file or --input, not both differing.")
        resolved_input = pos_input or opt_input or options["default_input"]

        try:
            summary = register_timing_session_items_from_file(
                resolved_input,
                dry_run=bool(options["dry_run"]),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        details = "; ".join(
            f"{entry['title']} ({entry['item_count']} items: "
            f"{', '.join(str(n) for n in entry['item_numbers'])})"
            for entry in summary["procurements"]
        )
        verb = "Dry-run validated" if summary["dry_run"] else "Registered"
        suffix = " No changes written." if summary["dry_run"] else ""
        self.stdout.write(
            f"{verb} {summary['items_count']} item(s) across "
            f"{summary['procurements_count']} procurement(s): {details}.{suffix}"
        )
