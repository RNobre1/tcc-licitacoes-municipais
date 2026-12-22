"""Comportamento de ``\\pendente`` nos modos padrão e limpo (``pendencia.sty``).

No modo limpo (``\\ufopalimpo`` definido antes do pacote), o marcador não deve
imprimir nada e precisa preservar a pontuação e o espaçamento do texto ao redor:
não pode deixar espaço antes de pontuação (``a \\pendente{x}.`` → ``a.``),
não pode colar nem duplicar espaço entre palavras (``a \\pendente{x} b`` → ``a b``)
e não pode introduzir espaço nem linha em branco quando aparece no começo, no
fim ou sozinho num parágrafo.

Fora do modo limpo, continua imprimindo ``[PENDENTE]`` em vermelho.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests import leitura_pdf

RAIZ = Path(__file__).resolve().parent.parent
COMUM = RAIZ / "texto" / "comum"

pytestmark = pytest.mark.lento

FONTE_MINIMA = r"""\documentclass{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[brazil]{babel}
\usepackage{pendencia}
\pdfcompresslevel=0
\setlength{\parindent}{0pt}
\pagestyle{empty}
\begin{document}
refespaco: a b

refantes

refdepois

refcomeco

ponto: a \pendente{marcadorvisivel}. b

virgula: a \pendente{x}, b

pontovirgula: a \pendente{x}; b

doispontos: a \pendente{x}: b

parentese: (a \pendente{x}) b

interrogacao: a \pendente{x}? b

exclamacao: a \pendente{x}! b

colado: a\pendente{x}. b

espaco: a \pendente{x} b

\pendente{x} comecolinha

fim: fimlinha \pendente{x}

anteslimpo

\pendente{x}

depoislimpo
\end{document}
"""

_PALAVRA_CAIXA = re.compile(
    r'xMin="([\d.]+)"\s+yMin="([\d.]+)"\s+xMax="([\d.]+)"\s+yMax="([\d.]+)">([^<]+)</word>'
)


def _compilar_minimo(pasta: Path, *, modo_limpo: bool) -> Path:
    for binario in ("latexmk", "pdftotext"):
        if shutil.which(binario) is None:
            pytest.skip(f"'{binario}' não encontrado no PATH")

    pasta.mkdir(parents=True, exist_ok=True)
    fonte = pasta / "amostra.tex"
    fonte.write_text(FONTE_MINIMA, encoding="utf-8")

    cmd = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error"]
    if modo_limpo:
        cmd.append(r"-usepretex=\def\ufopalimpo{}")
    cmd.append(fonte.name)

    ambiente = {
        **os.environ,
        "TEXINPUTS": f"{COMUM}{os.pathsep}{os.environ.get('TEXINPUTS', '')}",
    }
    resultado = subprocess.run(
        cmd,
        cwd=pasta,
        env=ambiente,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    pdf = pasta / "amostra.pdf"
    if resultado.returncode != 0 or not pdf.is_file():
        pytest.fail(
            f"compilação mínima falhou (modo_limpo={modo_limpo}):\n"
            + "\n".join(resultado.stdout.splitlines()[-20:])
        )
    return pdf


def _linhas(pdf: Path) -> list[str]:
    texto = leitura_pdf.texto(pdf)
    return [linha.strip() for linha in texto.replace("\x0c", "").splitlines()]


def _palavras(pdf: Path) -> list[tuple[float, float, float, float, str]]:
    leitura_pdf.exige("pdftotext")
    resultado = subprocess.run(
        ["pdftotext", "-bbox", str(pdf), "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return [
        (float(x0), float(y0), float(x1), float(y1), texto)
        for x0, y0, x1, y1, texto in _PALAVRA_CAIXA.findall(resultado.stdout)
    ]


def _busca_palavra(
    palavras: list[tuple[float, float, float, float, str]], texto: str
) -> tuple[float, float, float, float, str]:
    for item in palavras:
        if item[4] == texto:
            return item
    raise AssertionError(f"palavra {texto!r} não encontrada na saída do pdftotext -bbox")


@pytest.fixture(scope="module")
def pdf_limpo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _compilar_minimo(tmp_path_factory.mktemp("pendencia_limpo"), modo_limpo=True)


@pytest.fixture(scope="module")
def pdf_padrao(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _compilar_minimo(tmp_path_factory.mktemp("pendencia_padrao"), modo_limpo=False)


@pytest.mark.parametrize(
    ("rotulo", "esperado"),
    [
        ("ponto", "ponto: a. b"),
        ("virgula", "virgula: a, b"),
        ("pontovirgula", "pontovirgula: a; b"),
        ("doispontos", "doispontos: a: b"),
        ("parentese", "parentese: (a) b"),
        ("interrogacao", "interrogacao: a? b"),
        ("exclamacao", "exclamacao: a! b"),
        ("colado", "colado: a. b"),
    ],
)
def test_modo_limpo_nao_deixa_espaco_antes_de_pontuacao(
    pdf_limpo: Path, rotulo: str, esperado: str
):
    linhas = [linha for linha in _linhas(pdf_limpo) if linha.startswith(f"{rotulo}:")]
    assert linhas == [esperado], f"esperado {esperado!r}, obtido {linhas!r}"


def test_modo_limpo_preserva_um_espaco_entre_palavras(pdf_limpo: Path):
    linhas = [linha for linha in _linhas(pdf_limpo) if linha.startswith("espaco:")]
    assert linhas == ["espaco: a b"]

    palavras = _palavras(pdf_limpo)
    idx_ref = next(i for i, p in enumerate(palavras) if p[4] == "refespaco:")
    largura_ref = palavras[idx_ref + 2][0] - palavras[idx_ref + 1][2]

    idx_esp = next(i for i, p in enumerate(palavras) if p[4] == "espaco:")
    largura_esp = palavras[idx_esp + 2][0] - palavras[idx_esp + 1][2]
    assert largura_esp == pytest.approx(largura_ref, abs=0.5), (
        f"espaço entre 'a' e 'b' ({largura_esp:.2f}pt) difere do normal ({largura_ref:.2f}pt)"
    )


def test_modo_limpo_nao_deixa_espaco_no_comeco_nem_no_fim(pdf_limpo: Path):
    linhas = _linhas(pdf_limpo)
    assert "comecolinha" in linhas
    assert "fim: fimlinha" in linhas

    palavras = _palavras(pdf_limpo)
    x_ref = _busca_palavra(palavras, "refcomeco")[0]
    x_comeco = _busca_palavra(palavras, "comecolinha")[0]
    assert x_comeco == pytest.approx(x_ref, abs=0.2)


def test_modo_limpo_sozinho_no_paragrafo_nao_cria_linha_em_branco(pdf_limpo: Path):
    linhas = _linhas(pdf_limpo)
    idx_antes = linhas.index("anteslimpo")
    assert linhas[idx_antes + 1] == "depoislimpo"

    palavras = _palavras(pdf_limpo)
    salto_ref = _busca_palavra(palavras, "refdepois")[1] - _busca_palavra(palavras, "refantes")[1]
    salto_limpo = (
        _busca_palavra(palavras, "depoislimpo")[1] - _busca_palavra(palavras, "anteslimpo")[1]
    )
    assert salto_limpo == pytest.approx(salto_ref, abs=0.5)


def test_modo_limpo_suprime_todo_o_marcador(pdf_limpo: Path):
    texto = leitura_pdf.texto(pdf_limpo)
    assert "PENDENTE" not in texto
    assert "marcadorvisivel" not in texto


def test_modo_padrao_mantem_marcador_pendente_em_vermelho(pdf_padrao: Path):
    texto = leitura_pdf.texto(pdf_padrao)
    assert "[PENDENTE] marcadorvisivel" in texto
    assert b"1 0 0 rg" in pdf_padrao.read_bytes()
