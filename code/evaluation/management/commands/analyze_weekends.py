"""Management command to analyze January controlled weekend timing exports (C52)."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.weekend_timing_analysis import (
    WeekendInput,
    analyze_weekends,
    render_weekend_report_text,
)


class Command(BaseCommand):
    help = (
        "Analyze 1 or 2 January controlled weekends (Saturday & Sunday plans and exports) "
        "and write JSON plus a short Portuguese report."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--w1-sat-plan",
            type=str,
            required=False,
            default=None,
            help="Weekend 1 Saturday plan JSON path.",
        )
        parser.add_argument(
            "--w1-sat-exports",
            nargs="+",
            type=str,
            required=False,
            default=None,
            help="Weekend 1 Saturday export JSON path(s).",
        )
        parser.add_argument(
            "--w1-sun-plan",
            type=str,
            required=False,
            default=None,
            help="Weekend 1 Sunday plan JSON path.",
        )
        parser.add_argument(
            "--w1-sun-exports",
            nargs="+",
            type=str,
            required=False,
            default=None,
            help="Weekend 1 Sunday export JSON path(s).",
        )
        parser.add_argument(
            "--w2-sat-plan",
            type=str,
            default=None,
            help="Weekend 2 Saturday plan JSON path (optional).",
        )
        parser.add_argument(
            "--w2-sat-exports",
            nargs="+",
            type=str,
            default=None,
            help="Weekend 2 Saturday export JSON path(s) (optional).",
        )
        parser.add_argument(
            "--w2-sun-plan",
            type=str,
            default=None,
            help="Weekend 2 Sunday plan JSON path (optional).",
        )
        parser.add_argument(
            "--w2-sun-exports",
            nargs="+",
            type=str,
            default=None,
            help="Weekend 2 Sunday export JSON path(s) (optional).",
        )
        parser.add_argument(
            "--estimated-values",
            type=str,
            default=None,
            help="Optional JSON file with per-item estimated values in current_tool and system.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help=(
                "Output JSON path (defaults next to --w1-sat-plan as analise-fins-de-semana.json)."
            ),
        )
        parser.add_argument(
            "--text-output",
            type=str,
            default=None,
            help="Output Portuguese text path (defaults to --output with .txt suffix).",
        )

    def handle(self, *args, **options):
        w1_vals = [
            options.get("w1_sat_plan"),
            options.get("w1_sat_exports"),
            options.get("w1_sun_plan"),
            options.get("w1_sun_exports"),
        ]
        if not all(w1_vals):
            raise CommandError(
                "São obrigatórios os quatro argumentos do fim de semana 1 "
                "(--w1-sat-plan, --w1-sat-exports, --w1-sun-plan, --w1-sun-exports)."
            )

        w2_vals = [
            options.get("w2_sat_plan"),
            options.get("w2_sat_exports"),
            options.get("w2_sun_plan"),
            options.get("w2_sun_exports"),
        ]
        if any(w2_vals) and not all(w2_vals):
            raise CommandError(
                "Informe todos os quatro argumentos do fim de semana 2 "
                "(--w2-sat-plan, --w2-sat-exports, --w2-sun-plan, --w2-sun-exports) "
                "juntos, ou não informe nenhum deles."
            )

        weekends = [
            WeekendInput(
                weekend_number=1,
                saturday_plan_path=Path(options["w1_sat_plan"]),
                saturday_export_paths=[Path(p) for p in options["w1_sat_exports"]],
                sunday_plan_path=Path(options["w1_sun_plan"]),
                sunday_export_paths=[Path(p) for p in options["w1_sun_exports"]],
            )
        ]
        if all(w2_vals):
            weekends.append(
                WeekendInput(
                    weekend_number=2,
                    saturday_plan_path=Path(options["w2_sat_plan"]),
                    saturday_export_paths=[Path(p) for p in options["w2_sat_exports"]],
                    sunday_plan_path=Path(options["w2_sun_plan"]),
                    sunday_export_paths=[Path(p) for p in options["w2_sun_exports"]],
                )
            )

        out_opt = options.get("output")
        output_path = (
            Path(out_opt)
            if out_opt
            else (Path(options["w1_sat_plan"]).parent / "analise-fins-de-semana.json")
        )
        txt_opt = options.get("text_output")
        text_output_path = Path(txt_opt) if txt_opt else output_path.with_suffix(".txt")
        est_opt = options.get("estimated_values")

        try:
            result = analyze_weekends(
                weekends,
                estimated_values_path=Path(est_opt) if est_opt else None,
                output_path=output_path,
                text_output_path=text_output_path,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        report_text = render_weekend_report_text(result)
        self.stdout.write(report_text)
        self.stdout.write(f"JSON gravado em {output_path} e relatório em {text_output_path}.")
