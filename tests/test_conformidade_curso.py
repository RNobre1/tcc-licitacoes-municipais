"""Conformidade do alvo de layout do curso com o modelo cedido pela orientação.

Há uma diferença de natureza entre este teste e o do alvo da SBC, e ela precisa
estar clara para quem ler uma falha aqui.

O alvo da SBC é conferido contra o ``.sty`` **publicado** pela SBC: há
especificação normativa, e o teste compara a nossa geometria com a dela. Já o
modelo do curso chegou apenas como **PDF**, sem arquivo de estilo. Não existe
especificação para comparar — existe um documento impresso, do qual se mede.

Por isso o que se verifica aqui é **semelhança ao modelo dentro de uma
tolerância**, e não conformidade a uma norma. Uma falha significa que o alvo se
afastou do modelo, não que violou uma regra: pode ser defeito nosso, ou pode ser
que o modelo tenha sido substituído por outro. As duas hipóteses merecem olhar
antes de mexer no ``.sty``.

A tolerância é de meio centímetro nas margens. Medição sobre PDF carrega o erro
de quem mede régua em papel: a caixa de uma palavra não coincide com a margem
tipográfica, porque depende da letra que começa e termina a linha.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from scripts.medir_geometria_pdf import PONTO_POR_CM, caixas, medir
from tests import leitura_pdf
from tests.execucao import executar

RAIZ = Path(__file__).resolve().parent.parent
MODELO = RAIZ / "docs" / "normas" / "exemplo-tcc-savio-artigo.pdf"
NOSSO = RAIZ / "texto" / "tcc1" / "main-curso.pdf"
FONTE = RAIZ / "texto" / "tcc1" / "main-curso.tex"

# Meio centímetro. Ver o cabeçalho para o porquê de não ser mais apertado.
TOLERANCIA_CM = 0.5


def _cm(pontos: float) -> float:
    return pontos / PONTO_POR_CM


@pytest.fixture(scope="module")
def medidas() -> tuple[dict[str, float], dict[str, float]]:
    if not MODELO.is_file():
        pytest.skip(
            f"{MODELO.relative_to(RAIZ)} não está nesta máquina. É trabalho de "
            "terceiro, mantido fora do versionamento pela política do projeto."
        )
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext não encontrado")
    if not NOSSO.is_file():
        pytest.skip(f"{NOSSO.relative_to(RAIZ)} não compilado — rode `make pdf-curso`")
    return medir(MODELO, 3, 14), medir(NOSSO, 2, 8)


def test_o_alvo_do_curso_existe():
    assert FONTE.is_file(), (
        f"{FONTE.relative_to(RAIZ)} não existe. O alvo do curso é um dos três "
        "layouts do mesmo conteúdo."
    )


def test_o_alvo_do_curso_usa_as_mesmas_secoes_dos_outros():
    """Conteúdo é único: três layouts, uma fonte de texto.

    Guarda contra a tentação de copiar seções para o alvo novo em vez de incluí-las.
    """
    import re

    entradas = re.compile(r"\\input\{(secoes/[^}]+)\}")
    curso = entradas.findall(FONTE.read_text(encoding="utf-8"))
    sibi = entradas.findall((RAIZ / "texto" / "tcc1" / "main.tex").read_text(encoding="utf-8"))
    assert curso, "o alvo do curso não inclui nenhuma seção"
    assert curso == sibi, (
        f"o alvo do curso e o do SIBI incluem seções diferentes:\n  curso: {curso}\n  SIBI : {sibi}"
    )


@pytest.mark.lento
def test_o_alvo_do_curso_compila():
    """Lento, porque compila na pasta do documento.

    Fora desse grupo, ele rodava ao mesmo tempo que os outros testes de compilação,
    e os dois escreviam no mesmo arquivo auxiliar. No CI, o grupo rápido não tem
    LaTeX, e o teste só pulava.
    """
    if not shutil.which("latexmk"):
        pytest.skip("latexmk não encontrado")
    resultado = executar(
        ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "main-curso.tex"],
        cwd=RAIZ / "texto" / "tcc1",
    )
    assert resultado.returncode == 0, "o alvo do curso não compila"
    assert NOSSO.is_file()


@pytest.mark.lento
@pytest.mark.parametrize("margem", ["esquerda", "direita", "topo"])
def test_margens_proximas_do_modelo(
    medidas: tuple[dict[str, float], dict[str, float]], margem: str
):
    """A margem inferior fica fora: o rodapé institucional do modelo a desloca."""
    modelo, nosso = medidas
    diferenca = abs(_cm(modelo[margem]) - _cm(nosso[margem]))
    assert diferenca <= TOLERANCIA_CM, (
        f"margem {margem}: modelo {_cm(modelo[margem]):.2f} cm, "
        f"nosso {_cm(nosso[margem]):.2f} cm, diferença {diferenca:.2f} cm "
        f"acima da tolerância de {TOLERANCIA_CM} cm"
    )


@pytest.mark.lento
def test_entrelinha_proxima_do_modelo(medidas: tuple[dict[str, float], dict[str, float]]):
    """Entrelinha muda o número de páginas mais que qualquer margem."""
    modelo, nosso = medidas
    diferenca = abs(modelo["entrelinha"] - nosso["entrelinha"])
    assert diferenca <= 2.0, (
        f"entrelinha: modelo {modelo['entrelinha']:.1f} pt, "
        f"nosso {nosso['entrelinha']:.1f} pt, diferença {diferenca:.1f} pt"
    )


@pytest.mark.lento
def test_corpo_de_letra_proximo_do_modelo(medidas: tuple[dict[str, float], dict[str, float]]):
    modelo, nosso = medidas
    diferenca = abs(modelo["altura_letra"] - nosso["altura_letra"])
    assert diferenca <= 1.5, (
        f"altura de letra: modelo {modelo['altura_letra']:.2f} pt, "
        f"nosso {nosso['altura_letra']:.2f} pt"
    )


# --- Cabeçalho e rodapé -------------------------------------------------------

PAGINAS_DA_SONDA = 12  # número e total com dois algarismos, o caso mais largo


def _rodape_declarado() -> str:
    """O texto de rodapé que o documento real pede ao estilo."""
    achado = re.search(r"\\cursorodape\{([^}]*)\}", FONTE.read_text(encoding="utf-8"))
    assert achado, "main-curso.tex não declara o texto do rodapé"
    return achado.group(1)


@pytest.fixture(scope="module")
def sonda(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Páginas quase vazias com o estilo e o rodapé de verdade.

    Fora do documento real de propósito: o que se mede é o cabeçalho e o rodapé,
    sem depender do que o texto põe na página.
    """
    destino = tmp_path_factory.mktemp("rodape")
    for pacote in (RAIZ / "texto" / "comum").glob("*.sty"):
        shutil.copy(pacote, destino)
    paginas = "\\newpage ".join(["Corpo."] * PAGINAS_DA_SONDA)
    (destino / "sonda.tex").write_text(
        "\\documentclass[12pt,a4paper]{article}\n\\usepackage{curso-tcc}\n"
        f"\\cursorodape{{{_rodape_declarado()}}}\n"
        f"\\begin{{document}}\n{paginas}\n\\cursofim\n\\end{{document}}\n",
        encoding="utf-8",
    )
    return leitura_pdf.compilar(destino, "sonda.tex")


@pytest.mark.lento
def test_nada_se_sobrepoe_no_cabecalho_e_no_rodape(sonda: Path):
    """Texto impresso sobre texto não se lê, qualquer que seja o conteúdo."""
    palavras = caixas(sonda, 1, PAGINAS_DA_SONDA)
    sobrepostas = [
        f"página {a.pagina}: x {a.x0:.0f}-{a.x1:.0f} sobre x {b.x0:.0f}-{b.x1:.0f}, y {a.y0:.0f}"
        for i, a in enumerate(palavras)
        for b in palavras[i + 1 :]
        if a.pagina == b.pagina
        and min(a.x1, b.x1) - max(a.x0, b.x0) > 0.5
        and min(a.y1, b.y1) - max(a.y0, b.y0) > 0.5
    ]
    assert sobrepostas == [], f"{len(sobrepostas)} sobreposições: {sobrepostas[:4]}"


@pytest.mark.lento
def test_toda_pagina_traz_o_numero_o_total_e_o_rodape(sonda: Path):
    """Guarda do que o conserto de uma sobreposição não pode apagar."""
    assert leitura_pdf.paginas(sonda) == PAGINAS_DA_SONDA
    for n in range(1, PAGINAS_DA_SONDA + 1):
        pagina = " ".join(leitura_pdf.texto_da_pagina(sonda, n).split())
        for esperado in (
            f"{n} de {PAGINAS_DA_SONDA}",
            _rodape_declarado(),
            "www.ufopa.edu.br",
        ):
            assert esperado in pagina, f"página {n} sem '{esperado}': {pagina}"


# --- Numeração de seção -------------------------------------------------------


@pytest.mark.lento
def test_o_ponto_da_numeracao_fica_no_titulo_e_nao_na_referencia(
    tmp_path_factory: pytest.TempPathFactory,
):
    """O modelo escreve "2. Título", mas cita "a Seção 2", sem o ponto.

    Com o ponto dentro do número, o texto saía "na subseção 5.3., e" e "4.2.4..".
    """
    destino = tmp_path_factory.mktemp("numeracao")
    for pacote in (RAIZ / "texto" / "comum").glob("*.sty"):
        shutil.copy(pacote, destino)
    (destino / "numeracao.tex").write_text(
        "\\documentclass[12pt,a4paper]{article}\n\\usepackage{curso-tcc}\n"
        "\\begin{document}\n"
        "\\section{Alfa}\\label{a}\n\\subsection{Beta}\\label{b}\n"
        "\\subsubsection{Gama}\\label{c}\n"
        "Citadas: \\ref{a}, \\ref{b}, \\ref{c}, fim.\n"
        "\\cursofim\n\\end{document}\n",
        encoding="utf-8",
    )
    pdf = leitura_pdf.compilar(destino, "numeracao.tex")
    pagina = " ".join(leitura_pdf.texto_da_pagina(pdf, 1).split())
    for titulo in ("1. Alfa", "1.1. Beta", "1.1.1. Gama"):
        assert titulo in pagina, f"título sem o ponto do modelo: {pagina}"
    assert "Citadas: 1, 1.1, 1.1.1, fim." in pagina, f"referência com ponto: {pagina}"
