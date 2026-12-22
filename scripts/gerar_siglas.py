"""Deriva a lista pré-textual de abreviaturas e siglas a partir de ``scripts/siglas.py``.

Uso::

    python scripts/gerar_siglas.py            # escreve texto/comum/siglas-lista.tex
    python scripts/gerar_siglas.py --conferir # só verifica se está atualizado

O arquivo gerado não deve ser editado à mão: ``tests/test_siglas.py`` falha
se o disco divergir do manifesto.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# Permite tanto `python scripts/gerar_siglas.py` quanto `python -m scripts.gerar_siglas`.
if __package__ in (None, ""):
    sys.path.insert(0, str(RAIZ))

from scripts import normas_ufopa, siglas  # noqa: E402

AVISO = "ARQUIVO GERADO — não edite à mão. Fonte: scripts/siglas.py"


def gerar_tex() -> str:
    """Gera a relação alfabética das siglas em LaTeX, sem números de página."""
    citacao = normas_ufopa.GUIA_CITACAO_ABNT.rstrip(".")
    linhas = [
        f"% {AVISO}",
        f"% Norma: {citacao} (seção 3.2.9.3).",
        r"\begin{tabularx}{\textwidth}{@{}l@{\hspace{1.5em}}X@{}}",
    ]
    for item in siglas.ordenadas():
        linhas.append(f"{item.sigla} & {item.extenso_latex()} \\\\")
    linhas += [
        r"\end{tabularx}",
        "",
    ]
    return "\n".join(linhas)


ALVOS: dict[str, Callable[[], str]] = {
    "texto/comum/siglas-lista.tex": gerar_tex,
}


def main(argv: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument(
        "--conferir",
        action="store_true",
        help="não escreve; sai com código 1 se algum arquivo estiver desatualizado",
    )
    argumentos = analisador.parse_args(argv)

    desatualizados: list[str] = []
    for destino, gerador in ALVOS.items():
        caminho = RAIZ / destino
        conteudo = gerador()
        atual = caminho.read_text(encoding="utf-8") if caminho.is_file() else None
        if atual == conteudo:
            continue
        if argumentos.conferir:
            desatualizados.append(destino)
            continue
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(conteudo, encoding="utf-8")
        print(f"gerado: {destino}")

    if desatualizados:
        print("desatualizados (rode `python scripts/gerar_siglas.py`):", file=sys.stderr)
        for destino in desatualizados:
            print(f"  - {destino}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
