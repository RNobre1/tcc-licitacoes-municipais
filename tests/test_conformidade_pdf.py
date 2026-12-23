"""Conformidade do PDF compilado com o manifesto de normas da UFOPA.

Compilar sem erro não prova nada sobre formatação: um `.sty` errado compila
perfeitamente e entrega um PDF fora da norma. Estes testes abrem o PDF gerado e
medem o que ele realmente entrega.

São lentos (compilam o documento). Rode só eles com:

    pytest -m lento

E o resto com:

    pytest -m "not lento"
"""

from __future__ import annotations

import re
import shutil
import statistics
from pathlib import Path

import pytest

from scripts import normas_ufopa
from tests import leitura_pdf
from tests.execucao import executar
from tests.leitura_pdffonts import fontes_bitmap, fontes_nao_embutidas

RAIZ = Path(__file__).resolve().parent.parent
DOCUMENTOS = ["tcc1", "tcc2"]
MARCADOR_PENDENTE = "PENDENTE"

pytestmark = pytest.mark.lento


# --- Infraestrutura -----------------------------------------------------------
# A leitura do PDF vive em tests/leitura_pdf.py desde que o alvo SBC passou a
# precisar dos mesmos utilitários. Ver a nota naquele módulo: duas suítes com
# duas cópias das mesmas funções seria a duplicação que o projeto proíbe.

_exige = leitura_pdf.exige
_texto = leitura_pdf.texto
_info = leitura_pdf.info
_caixas_de_palavra = leitura_pdf.caixas_de_palavra


@pytest.fixture(scope="session", params=DOCUMENTOS)
def pdf(request) -> Path:
    """Compila o documento e devolve o caminho do PDF."""
    return leitura_pdf.compilar(RAIZ / "texto" / request.param, "main.tex")


# --- Página -------------------------------------------------------------------


def test_pagina_e_a4(pdf: Path):
    tamanho = _info(pdf)["Page size"]
    largura, altura = (float(n) for n in re.findall(r"[\d.]+", tamanho)[:2])
    assert largura == pytest.approx(595.28, abs=1.0), f"largura fora do A4: {tamanho}"
    assert altura == pytest.approx(841.89, abs=1.0), f"altura fora do A4: {tamanho}"


def test_fonte_do_corpo_e_times(pdf: Path):
    """O guia admite Times ou Arial; o projeto usa Times (via Nimbus Roman)."""
    _exige("pdffonts")
    fontes = executar(["pdffonts", str(pdf)], exigir_sucesso=True).stdout
    assert re.search(r"Times|NimbusRom", fontes, re.IGNORECASE), (
        f"nenhuma fonte Times/Nimbus Roman embutida:\n{fontes}"
    )


def test_todas_as_fontes_estao_embutidas(pdf: Path):
    """PDF de entrega com fonte não embutida troca de tipografia na banca."""
    _exige("pdffonts")
    saida = executar(["pdffonts", str(pdf)], exigir_sucesso=True).stdout
    nao_embutidas = fontes_nao_embutidas(saida)
    assert nao_embutidas == [], f"fontes não embutidas: {nao_embutidas}\n{saida}"


def test_nenhuma_fonte_e_bitmap(pdf: Path):
    """Type 3 é fonte rasterizada: serrilha na tela e na impressão.

    Aparece quando falta a versão vetorial de uma fonte do encoding T1/TS1 e o
    TeX gera bitmap PK no lugar. O PDF continua válido e as fontes continuam
    embutidas — por isso o teste acima não pega.
    """
    _exige("pdffonts")
    saida = executar(["pdffonts", str(pdf)], exigir_sucesso=True).stdout
    bitmap = fontes_bitmap(saida)
    assert bitmap == [], f"fontes rasterizadas: {bitmap} — falta cm-super?\n{saida}"


# --- Margens ------------------------------------------------------------------

# O microtype projeta pontuação para fora da mancha de propósito (protrusão
# óptica): um ponto final no fim da linha ultrapassa a margem em cerca de 2 pt
# em Times 12. Isso é tipografia correta, não violação de norma. A folga existe
# para conviver com ela — o que estes testes precisam pegar é invasão
# estrutural: tabela mais larga que a mancha, figura sem escala, bloco de código
# sem quebra.
FOLGA_PROTRUSAO_PT = 3.0


def test_margem_esquerda_respeita_o_manifesto(pdf: Path):
    """Nenhuma palavra pode invadir os 3 cm da margem esquerda.

    Medido na última página do documento, que é textual em qualquer estágio de
    escrita — a capa e a folha de rosto têm caixas próprias.
    """
    esperado = normas_ufopa.em_pontos(normas_ufopa.valor("margem_esquerda"))
    pagina = int(_info(pdf)["Pages"])
    caixas = _caixas_de_palavra(pdf, pagina)
    if not caixas:
        pytest.skip("última página sem texto extraível")
    menor_x = min(x0 for x0, _, _, _ in caixas)
    assert menor_x >= esperado - FOLGA_PROTRUSAO_PT, (
        f"texto invade a margem esquerda: {menor_x:.1f}pt < {esperado:.1f}pt"
    )


def test_margem_direita_respeita_o_manifesto(pdf: Path):
    esperado = normas_ufopa.em_pontos(normas_ufopa.valor("margem_direita"))
    largura = float(re.findall(r"[\d.]+", _info(pdf)["Page size"])[0])
    limite = largura - esperado
    pagina = int(_info(pdf)["Pages"])
    caixas = _caixas_de_palavra(pdf, pagina)
    if not caixas:
        pytest.skip("última página sem texto extraível")
    maior_x = max(x1 for _, _, x1, _ in caixas)
    assert maior_x <= limite + FOLGA_PROTRUSAO_PT, (
        f"texto invade a margem direita: {maior_x:.1f}pt > {limite:.1f}pt"
    )


# --- Espaçamento vertical -----------------------------------------------------

# O TeX mede em pontos de 1/72,27 de polegada, e o PDF, em pontos de 1/72.
PT_DO_TEX_NO_PDF = 72 / 72.27

# Entrelinha simples da classe `article` em corpo 12. É a do LaTeX, e não do
# guia, que diz "espaço simples" sem dar medida.
ENTRELINHA_SIMPLES = 14.5 * PT_DO_TEX_NO_PDF

FOLGA_ENTRELINHA_PT = 0.6


def _paginas_da_lista_de_referencias(pdf: Path) -> list[int]:
    total = leitura_pdf.paginas(pdf)
    for n in range(total, 0, -1):
        if re.search(r"^\s*REFERÊNCIAS\s*$", leitura_pdf.texto_da_pagina(pdf, n), re.MULTILINE):
            return list(range(n, total + 1))
    return []


def test_corpo_do_texto_sai_em_espaco_um_e_meio(pdf: Path):
    """Guia, 2.4: o texto em 1,5 entre linhas.

    A medida é a do pacote `setspace`, que conta 1,5 sobre o corpo da letra. Vale
    a distância mais comum entre linhas, porque título, tabela e nota têm a sua.
    """
    esperado = 1.5 * float(normas_ufopa.valor("corpo_fonte_pt")) * PT_DO_TEX_NO_PDF
    referencias = _paginas_da_lista_de_referencias(pdf)
    ultima = referencias[0] if referencias else leitura_pdf.paginas(pdf) + 1
    saltos = [
        round(salto, 1)
        for pagina in range(1, ultima)
        for salto in leitura_pdf.saltos_de_linha(pdf, pagina)
    ]
    mais_comum = statistics.mode(saltos)
    assert mais_comum == pytest.approx(esperado, abs=FOLGA_ENTRELINHA_PT), (
        f"entrelinha do corpo: {mais_comum:.1f} pt, esperado {esperado:.1f} pt"
    )


def test_referencias_saem_em_espaco_simples_com_uma_linha_em_branco(pdf: Path):
    """Guia, 2.4: referências em espaço simples, separadas por um espaço simples.

    Dentro de uma entrada, a distância é a entrelinha simples; entre duas, é o
    dobro, que é uma linha simples em branco.
    """
    paginas = _paginas_da_lista_de_referencias(pdf)
    if not paginas:
        pytest.skip("documento sem lista de referências")
    # O primeiro salto da lista é o do título, que segue outra regra.
    saltos = [salto for pagina in paginas for salto in leitura_pdf.saltos_de_linha(pdf, pagina)][1:]
    dentro = [salto for salto in saltos if salto < 1.5 * ENTRELINHA_SIMPLES]
    entre = [salto for salto in saltos if 1.5 * ENTRELINHA_SIMPLES <= salto < 40]
    assert dentro and entre, "lista de referências curta demais para medir"
    assert statistics.median(dentro) == pytest.approx(
        ENTRELINHA_SIMPLES, abs=FOLGA_ENTRELINHA_PT
    ), f"dentro da referência: {statistics.median(dentro):.1f} pt"
    assert statistics.median(entre) == pytest.approx(
        2 * ENTRELINHA_SIMPLES, abs=FOLGA_ENTRELINHA_PT
    ), (
        f"entre referências: {statistics.median(entre):.1f} pt, "
        f"esperado {2 * ENTRELINHA_SIMPLES:.1f} pt (uma linha simples em branco)"
    )


# --- Resumo -------------------------------------------------------------------


def _bloco_do_resumo(pdf: Path) -> str | None:
    texto = _texto(pdf)
    achado = re.search(r"\bRESUMO\b(.*?)(?=Palavras-chave\s*:)", texto, re.IGNORECASE | re.DOTALL)
    return achado.group(1) if achado else None


def test_resumo_tem_entre_150_e_500_palavras(pdf: Path):
    bloco = _bloco_do_resumo(pdf)
    if bloco is None:
        pytest.skip("documento ainda não tem resumo")
    if MARCADOR_PENDENTE in bloco.upper():
        pytest.skip("resumo ainda marcado como pendente — escrever antes da entrega")
    palavras = len(bloco.split())
    assert normas_ufopa.RESUMO_MIN_PALAVRAS <= palavras <= normas_ufopa.RESUMO_MAX_PALAVRAS, (
        f"resumo com {palavras} palavras; a NBR 6028 exige entre "
        f"{normas_ufopa.RESUMO_MIN_PALAVRAS} e {normas_ufopa.RESUMO_MAX_PALAVRAS}"
    )


def test_palavras_chave_entre_3_e_5(pdf: Path):
    texto = _texto(pdf)
    achado = re.search(r"Palavras-chave\s*:(.+?)(?:\n\s*\n|$)", texto, re.DOTALL)
    if achado is None:
        pytest.skip("documento ainda não tem palavras-chave")
    bruto = achado.group(1)
    if MARCADOR_PENDENTE in bruto.upper():
        pytest.skip("palavras-chave ainda marcadas como pendentes")
    termos = [t.strip() for t in bruto.replace("\n", " ").strip().rstrip(".").split(";")]
    termos = [t for t in termos if t]
    assert normas_ufopa.PALAVRAS_CHAVE_MIN <= len(termos) <= normas_ufopa.PALAVRAS_CHAVE_MAX, (
        f"{len(termos)} palavras-chave ({termos}); o guia exige entre "
        f"{normas_ufopa.PALAVRAS_CHAVE_MIN} e {normas_ufopa.PALAVRAS_CHAVE_MAX}"
    )


# --- Citações -----------------------------------------------------------------


def test_citacao_no_texto_nao_usa_caixa_alta(pdf: Path):
    """NBR 10520:2023 — '(Canto, 2014)', nunca '(CANTO, 2014)'.

    Regressão do erro clássico de herdar o preâmbulo de trabalhos antigos, que
    usavam abntex2cite[alf] e produziam caixa alta.
    """
    texto = _texto(pdf)
    caixa_alta = re.findall(r"\(([A-ZÀ-Ú]{3,}(?:\s+[A-ZÀ-Ú]{2,})*),\s*\d{4}[a-z]?\)", texto)
    assert caixa_alta == [], (
        f"citações em caixa alta encontradas: {sorted(set(caixa_alta))}. "
        "O guia da UFOPA exige caixa e baixa no texto."
    )


# --- Referências: o "In:" dos trabalhos em anais ------------------------------

# No estilo ABNT, o traço depois de "In:" diz que o autor do trabalho é também o
# responsável pela obra inteira. Impresso no lugar de outro organizador, a
# referência afirma uma coisa falsa. O traço é uma régua desenhada, que o
# pdftotext devolve como vazio: sobra "In:" seguido direto do ponto.
TRACO_DEPOIS_DE_IN = re.compile(r"\bIn: ?\.")

ALVOS_ABNT = [
    (documento, fonte)
    for documento in DOCUMENTOS
    for fonte in ("main.tex", "main-curso.tex")
    if (RAIZ / "texto" / documento / fonte).is_file()
]

# Sonda: não depende do que o texto cita hoje. Os trabalhos saem na mesma página, e
# a ordem é a dos autores. No quarto, o organizador é o próprio autor, e ali o traço
# é o certo. Os dois últimos são de evento com nome, com e sem número.
SONDA_BIB = """
@inproceedings{a, author = {Alfa, Ana}, title = {Um}, booktitle = {Anais},
  editor = {Organizador, Bruno}, year = {2020}}
@inproceedings{b, author = {Gama, Gil}, title = {Dois}, booktitle = {Anais},
  editor = {Curador, Davi}, year = {2020}}
@inproceedings{c, author = {Iota, Ivo and Kapa, Kim and Lambda, Lia and Mu, Max},
  title = {Tres}, booktitle = {Anais},
  editor = {Editora, Elis and Feitor, Fabio and Gestor, Gina and Hora, Hugo}, year = {2020}}
@inproceedings{d, author = {Nunes, Noel}, title = {Quatro}, booktitle = {Anais},
  editor = {Nunes, Noel}, year = {2020}}
@inproceedings{e, author = {Omega, Olga}, title = {Cinco},
  booktitle = {Proceedings of the 3rd Synthetic Conference}, eventtitle = {Synthetic Conference},
  conference-number = {3}, conference-year = {2019}, venue = {Belterra},
  location = {New York}, publisher = {ACM}, year = {2020}}
@inproceedings{f, author = {Pi, Pia}, title = {Seis}, booktitle = {Anais do Encontro Sintético},
  eventtitle = {Encontro Sintético}, conference-year = {2018}, venue = {Alenquer},
  location = {Belém}, publisher = {Editora}, year = {2018}}
"""

# O que cada estilo pede do arquivo principal além de si mesmo.
SONDA_DO_ESTILO = {
    "ufopa-tcc": ("", ""),
    "curso-tcc": ("\\addbibresource{refs.bib}", "\\cursofim"),
}


def _texto_corrido(pdf: Path) -> str:
    return " ".join(_texto(pdf).split())


@pytest.mark.parametrize("estilo", sorted(SONDA_DO_ESTILO))
def test_trabalho_em_anais_sai_com_organizador_ou_evento(estilo: str, tmp_path: Path):
    for pacote in (RAIZ / "texto" / "comum").glob("*.sty"):
        shutil.copy(pacote, tmp_path)
    preambulo, fim = SONDA_DO_ESTILO[estilo]
    (tmp_path / "refs.bib").write_text(SONDA_BIB, encoding="utf-8")
    (tmp_path / "sonda.tex").write_text(
        "\\documentclass[12pt,a4paper]{article}\n"
        f"\\usepackage{{{estilo}}}\n{preambulo}\n"
        f"\\begin{{document}}\n\\nocite{{*}}\\printbibliography\n{fim}\n\\end{{document}}\n",
        encoding="utf-8",
    )
    texto = _texto_corrido(leitura_pdf.compilar(tmp_path, "sonda.tex"))
    for esperado in ("In: ORGANIZADOR, Bruno", "In: CURADOR, Davi", "In: EDITORA, Elis"):
        assert esperado in texto, f"{estilo}: falta '{esperado}' em:\n{texto}"
    # O modelo é o do guia: "In: EVENTO, 13., 2010, Salvador. Anais [...]. Local: Editora, ano."
    for esperado in (
        "In: SYNTHETIC CONFERENCE, 3., 2019, Belterra. Proceedings [...]. New York: ACM, 2020.",
        "In: ENCONTRO SINTÉTICO, 2018, Alenquer. Anais [...]. Belém: Editora, 2018.",
    ):
        assert esperado in texto, f"{estilo}: falta '{esperado}' em:\n{texto}"
    tracos = len(TRACO_DEPOIS_DE_IN.findall(texto))
    assert tracos == 1, (
        f"{estilo}: {tracos} traços depois de 'In:'; só o trabalho cujo organizador "
        f"é o próprio autor leva traço:\n{texto}"
    )


@pytest.mark.parametrize(("documento", "fonte"), ALVOS_ABNT)
def test_nenhuma_referencia_imprime_traco_de_autor_repetido_depois_de_in(
    documento: str, fonte: str
):
    """A mesma regra sobre o que é entregue.

    Se um dia houver trabalho cujo organizador é o próprio autor, o traço passa a
    ser o certo nele, e este teste precisa passar a olhar o ``refs.bib``.
    """
    texto = _texto_corrido(leitura_pdf.compilar(RAIZ / "texto" / documento, fonte))
    achados = [
        texto[max(m.start() - 90, 0) : m.end() + 40] for m in TRACO_DEPOIS_DE_IN.finditer(texto)
    ]
    assert achados == [], f"{documento}/{fonte}: traço depois de 'In:' em {achados}"
