"""Management command to score blind R1 top-10 judgments against chave-nao-abrir.json (Part B)."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.judgment_pool import _atomic_write_json
from evaluation.battery.judgment_score import score_judged_pool


class Command(BaseCommand):
    help = "Score blind R1 top-10 judgment exports against chave-nao-abrir.json."

    def add_arguments(self, parser):
        parser.add_argument(
            "--key",
            type=str,
            required=True,
            help="Path to chave-nao-abrir.json.",
        )
        parser.add_argument(
            "judgments_pos",
            nargs="*",
            type=str,
            help="One or more judgment export JSON files (can also be passed via --judgments).",
        )
        parser.add_argument(
            "--judgments",
            nargs="+",
            type=str,
            default=None,
            help="One or more judgment export JSON files.",
        )
        parser.add_argument(
            "--primary-judge",
            type=str,
            default=None,
            help=(
                "Judge name to use as primary full-pool judge (auto-selected when one "
                "full-pool judge is given; required when multiple full-pool judges are supplied)."
            ),
        )
        parser.add_argument(
            "--allow-missing-pool-hash",
            action="store_true",
            default=False,
            help=(
                "Legacy compatibility only: allow judgment exports missing pool_sha256 "
                "even when the key carries pares_sha256."
            ),
        )
        parser.add_argument(
            "--allow-incomplete-sample",
            action="store_true",
            default=False,
            help=(
                "Allow sample-scope judgment exports to miss sample pairs "
                "(still refuses empty sample judgments, out-of-sample pairs, "
                "and any missing pair in full-pool judgments)."
            ),
        )
        parser.add_argument(
            "--exclude-agreement-pairs",
            nargs="+",
            type=str,
            default=None,
            help="Pair IDs to exclude from inter-judge agreement computations.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="Output JSON path (defaults next to --key as scored_judgments[_rehearsal].json).",
        )
        parser.add_argument(
            "--bootstrap-resamples",
            type=int,
            default=10000,
            help="Number of bootstrap resamples over items (default: 10000).",
        )
        parser.add_argument(
            "--permutation-resamples",
            type=int,
            default=10000,
            help="Number of paired permutation resamples (default: 10000).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="RNG seed for bootstrap CIs and permutation test (default: 42).",
        )

    def handle(self, *args, **options):
        key_path = Path(options["key"])
        pos_files = list(options.get("judgments_pos") or [])
        flag_files = list(options.get("judgments") or [])
        if pos_files and flag_files:
            raise CommandError(
                "Pass judgment files either positionally or via --judgments, not both."
            )
        raw_judgments = flag_files or pos_files
        if not raw_judgments:
            raise CommandError("At least one judgment export file is required.")

        out_opt = options.get("output")
        explicit_out = Path(out_opt) if out_opt else None

        try:
            result = score_judged_pool(
                key_path=key_path,
                judgment_paths=[Path(p) for p in raw_judgments],
                output_path=explicit_out,
                primary_judge=options.get("primary_judge"),
                allow_missing_pool_hash=bool(options.get("allow_missing_pool_hash")),
                allow_incomplete_sample=bool(options.get("allow_incomplete_sample")),
                exclude_agreement_pairs=options.get("exclude_agreement_pairs"),
                n_bootstrap_resamples=int(options["bootstrap_resamples"]),
                n_permutation_resamples=int(options["permutation_resamples"]),
                seed=int(options["seed"]),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        if explicit_out is not None:
            output_path = explicit_out
        else:
            default_name = (
                "scored_judgments_rehearsal.json"
                if result["rehearsal"]
                else "scored_judgments.json"
            )
            output_path = key_path.parent / default_name
            _atomic_write_json(output_path, result)

        fin = result["finalist"]
        dec = result["decisive"]
        diag = result["pool_diagnostics"]
        ci95 = dec["ci_95"]
        ci90 = dec["ci_90"]
        nsr = result["sensitivity"]["nao_sei_removed"]
        nsr_diff = f"{nsr['diff_mean']:+.4f}" if nsr["diff_mean"] is not None else "n/a"
        origins = ", ".join(
            f"{o['judge']}({o['pool_scope']}:{o['origin_source']})"
            for o in result["pool_provenance"]["judgments_origin"]
        )
        mode_label = "REHEARSAL" if result["rehearsal"] else "MEASUREMENT"
        self.stdout.write(
            f"[{mode_label}] Scored {dec['items_count']} items / {diag['pairs_count']} pairs "
            f"(corpus<10={diag['corpus_lt_10_count']}, judge={dec['judge']}, origins=[{origins}]): "
            f"P@10[{fin}]={dec['mean_p_at_10'][fin]:.4f}, "
            f"P@10[bm25]={dec['mean_p_at_10']['bm25']:.4f}, "
            f"diff={dec['diff_mean']:+.4f}, 95%CI=[{ci95[0]:+.4f},{ci95[1]:+.4f}], "
            f"90%CI=[{ci90[0]:+.4f},{ci90[1]:+.4f}], p={dec['permutation_p_value']:.4f}, "
            f"outcome={dec['acceptance']['outcome']} ({dec['acceptance']['direction']}); "
            f"nao_sei_removed diff={nsr_diff} (n={nsr['paired_items_count']}). "
            f"Written to {output_path}."
        )
        for agr in result["agreement"]:
            t3 = agr["three_category"]
            b2 = agr["binary_sim_vs_rest"]
            self.stdout.write(
                f"Agreement {agr['judge_a']} vs {agr['judge_b']} "
                f"({agr['shared_items_count']} items / {agr['shared_pairs_count']} pairs): "
                f"3-cat raw={t3['raw_agreement']:.4f} kappa={t3['cohens_kappa']:.4f} "
                f"95%CI=[{t3['cohens_kappa_ci_95'][0]:.4f},{t3['cohens_kappa_ci_95'][1]:.4f}]; "
                f"binary raw={b2['raw_agreement']:.4f} kappa={b2['cohens_kappa']:.4f} "
                f"95%CI=[{b2['cohens_kappa_ci_95'][0]:.4f},{b2['cohens_kappa_ci_95'][1]:.4f}]."
            )
