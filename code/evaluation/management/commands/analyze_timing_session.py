"""Management command to analyze R3 timing session exports against a plan JSON."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.timing_session_analysis import analyze_timing_session


class Command(BaseCommand):
    help = "Analyze R3 timing session export JSON file(s) against the recorded plan JSON."

    def add_arguments(self, parser):
        parser.add_argument(
            "--plan",
            type=str,
            required=True,
            help="Path to the timing session plan JSON file.",
        )
        parser.add_argument(
            "exports_pos",
            nargs="*",
            type=str,
            help="One or more timing session export JSON files (can also be passed via --exports).",
        )
        parser.add_argument(
            "--exports",
            nargs="+",
            type=str,
            default=None,
            help="One or more timing session export JSON files.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="Output JSON path (defaults next to --plan as timing_session_analysis.json).",
        )
        parser.add_argument(
            "--bootstrap-resamples",
            type=int,
            default=10000,
            help="Number of stratified bootstrap resamples (default: 10000).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="RNG seed for stratified bootstrap (default: 42).",
        )

    def handle(self, *args, **options):
        plan_path = Path(options["plan"])
        pos_files = list(options.get("exports_pos") or [])
        flag_files = list(options.get("exports") or [])
        if pos_files and flag_files:
            raise CommandError("Pass export files either positionally or via --exports, not both.")
        raw_exports = flag_files or pos_files
        if not raw_exports:
            raise CommandError("At least one timing session export file is required.")

        out_opt = options.get("output")
        output_path = (
            Path(out_opt) if out_opt else (plan_path.parent / "timing_session_analysis.json")
        )

        try:
            result = analyze_timing_session(
                plan_path=plan_path,
                export_paths=[Path(p) for p in raw_exports],
                output_path=output_path,
                n_bootstrap_resamples=int(options["bootstrap_resamples"]),
                seed=int(options["seed"]),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        if result.get("long_items"):
            self.stdout.write(
                f"Warning: long_items with active_seconds > 1800s (plan indices): "
                f"{result['long_items']}"
            )
        if result.get("gap_items"):
            self.stdout.write(
                f"Warning: gap_items with closed_gap or suspended_gap (plan indices): "
                f"{result['gap_items']}"
            )

        dec = result["decisive"]
        sens = result["sensitivity"]["without_no_price"]
        if result["complete"]:
            ci95 = dec["ci_95"]
            ci90 = dec["ci_90"]
            sens_ratio = f"{sens['ratio']:.4f}" if sens["ratio"] is not None else "n/a"
            self.stdout.write(
                f"R3 timing session analysis: done={result['done_items_count']}/"
                f"{result['plan_items_count']} (missing={result['missing_items_count']}), "
                f"geom_mean[system]={dec['geom_mean_seconds']['system']:.2f}s, "
                f"geom_mean[current_tool]={dec['geom_mean_seconds']['current_tool']:.2f}s, "
                f"ratio={dec['ratio']:.4f}, 95%CI=[{ci95[0]:.4f},{ci95[1]:.4f}], "
                f"90%CI=[{ci90[0]:.4f},{ci90[1]:.4f}], outcome={dec['outcome']}, "
                f"inconclusive_point_below_margin={dec['inconclusive_point_below_margin']}; "
                f"sensitivity(without no_price) ratio={sens_ratio}. "
                f"Written to {output_path}."
            )
        else:
            missing_n = result["missing_items_count"]
            p_gm = dec.get("partial_geom_mean_seconds")
            gm_sys = f"{p_gm['system']:.2f}s" if p_gm else "n/a"
            gm_cur = f"{p_gm['current_tool']:.2f}s" if p_gm else "n/a"
            p_ratio = (
                f"{dec['partial_ratio']:.4f}" if dec.get("partial_ratio") is not None else "n/a"
            )
            p_ci95 = (
                f"[{dec['partial_ci_95'][0]:.4f},{dec['partial_ci_95'][1]:.4f}]"
                if dec.get("partial_ci_95") is not None
                else "n/a"
            )
            p_ci90 = (
                f"[{dec['partial_ci_90'][0]:.4f},{dec['partial_ci_90'][1]:.4f}]"
                if dec.get("partial_ci_90") is not None
                else "n/a"
            )
            sens_p_ratio = (
                f"{sens['partial_ratio']:.4f}" if sens.get("partial_ratio") is not None else "n/a"
            )
            self.stdout.write(
                f"R3 timing session analysis: incompleto: {missing_n} itens faltam "
                f"(done={result['done_items_count']}/{result['plan_items_count']}); "
                f"partial_geom_mean[system]={gm_sys}, "
                f"partial_geom_mean[current_tool]={gm_cur}, "
                f"partial_ratio={p_ratio}, partial_95%CI={p_ci95}, partial_90%CI={p_ci90}; "
                f"sensitivity(without no_price) partial_ratio={sens_p_ratio}. "
                f"Written to {output_path}."
            )
