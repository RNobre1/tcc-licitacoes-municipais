"""Management command to draw weekend items and write Saturday/Sunday plans (C52)."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.weekend_timing_draw import WEEKEND_TARGET_SIZE, run_weekend_draw


class Command(BaseCommand):
    help = (
        "Draw up to 20 queue-ordered items, split into balanced groups A and B, and write "
        "Saturday and Sunday timing plans without overwriting existing files."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "input_file",
            nargs="?",
            type=str,
            default=None,
            help="Path to queue-ordered input JSON file (can also be passed via --input).",
        )
        parser.add_argument(
            "--input",
            type=str,
            default=None,
            help="Path to queue-ordered input JSON file.",
        )
        parser.add_argument(
            "--seed",
            type=int,
            required=False,
            default=None,
            help="Non-negative integer RNG seed (required and recorded in the plans).",
        )
        parser.add_argument(
            "--output-dir",
            type=str,
            required=False,
            default=None,
            help="Directory where plano-sabado.json, plano-domingo.json, and summary are written.",
        )
        parser.add_argument(
            "--first-weekend",
            action="store_true",
            default=False,
            help=(
                "Mark this draw as the first January weekend "
                "(mutually exclusive with --previous-plan)."
            ),
        )
        parser.add_argument(
            "--previous-plan",
            type=str,
            default=None,
            help="Path to a day plan JSON from the first weekend (refuses repeated procurements).",
        )
        parser.add_argument(
            "--sample-size",
            type=int,
            default=WEEKEND_TARGET_SIZE,
            help=f"Target number of items to draw (default: {WEEKEND_TARGET_SIZE}).",
        )
        parser.add_argument(
            "--allow-fewer",
            action="store_true",
            default=False,
            help="Allow drawing fewer than --sample-size items when the queue has no more items.",
        )
        parser.add_argument(
            "--rehearsal",
            action="store_true",
            default=False,
            help="Mark generated plans with rehearsal=true.",
        )

    def handle(self, *args, **options):
        pos_file = options.get("input_file")
        flag_file = options.get("input")
        if pos_file and flag_file and Path(pos_file) != Path(flag_file):
            raise CommandError("O argumento posicional e --input apontam para caminhos diferentes.")
        raw_input = flag_file or pos_file
        if not raw_input:
            raise CommandError(
                "É obrigatório informar o JSON de entrada (argumento posicional ou --input)."
            )

        seed = options.get("seed")
        if seed is None:
            raise CommandError("A semente (--seed) é obrigatória.")

        output_dir = options.get("output_dir")
        if not output_dir:
            raise CommandError("O diretório de saída (--output-dir) é obrigatório.")

        first_weekend = bool(options.get("first_weekend"))
        previous_plan = options.get("previous_plan")
        if first_weekend and previous_plan is not None:
            raise CommandError(
                "Informe apenas um entre --first-weekend e --previous-plan, nunca ambos."
            )
        if not first_weekend and previous_plan is None:
            raise CommandError(
                "É obrigatório informar --first-weekend (1º fim de semana) ou "
                "--previous-plan CAMINHO (2º fim de semana)."
            )

        try:
            summary = run_weekend_draw(
                input_path=Path(raw_input),
                output_dir=Path(output_dir),
                seed=int(seed),
                first_weekend=first_weekend,
                previous_plan_path=Path(previous_plan) if previous_plan is not None else None,
                sample_size=int(options["sample_size"]),
                allow_fewer=bool(options.get("allow_fewer")),
                rehearsal=bool(options.get("rehearsal")),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        if summary["fewer_than_target"]:
            self.stdout.write(
                f"Sorteados {summary['drawn_count']} de {summary['target_size']} itens "
                f"(amostra abaixo da meta com --allow-fewer; faltaram "
                f"{summary['missing_for_target']}; regra={summary['rule_target_size']}; "
                f"A={summary['group_a_count']}, "
                f"B={summary['group_b_count']}, seed={summary['seed']}, "
                f"input_sha256={summary['input_sha256']}). "
                f"Arquivos gravados em {summary['output_dir']}."
            )
        elif summary["below_rule_target"]:
            self.stdout.write(
                f"Sorteados {summary['drawn_count']} de {summary['rule_target_size']} itens "
                f"(amostra abaixo dos {summary['rule_target_size']} itens da regra com "
                f"--sample-size={summary['target_size']}; faltam "
                f"{summary['missing_for_rule_target']} para {summary['rule_target_size']}; "
                f"A={summary['group_a_count']}, B={summary['group_b_count']}, "
                f"seed={summary['seed']}, input_sha256={summary['input_sha256']}). "
                f"Arquivos gravados em {summary['output_dir']}."
            )
        else:
            self.stdout.write(
                f"Sorteados {summary['drawn_count']} itens (meta={summary['target_size']}; "
                f"A={summary['group_a_count']}, B={summary['group_b_count']}, "
                f"seed={summary['seed']}, input_sha256={summary['input_sha256']}). "
                f"Arquivos gravados em {summary['output_dir']}."
            )
