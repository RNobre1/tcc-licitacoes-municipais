"""Nenhum layout pode entregar conteúdo que passou da folha.

Tabela presa em ``[H]`` não quebra entre páginas. Quando cresce além da mancha, o
LaTeX compila sem erro, o PDF sai, e as últimas linhas simplesmente não existem:
o único sinal é um ``Overfull \\vbox`` no log. Foi assim que requisitos sumiram
dos três layouts sem ninguém ser avisado.

A regra tem duas camadas, e as duas são necessárias:

1. o log não acusa conteúdo além da altura da página;
2. toda linha identificada (RF, RNF, RN, R, UC) das tabelas da fonte aparece no
   PDF, no lugar da tabela. Citação no corpo do texto não conta.

Nada aqui lista tabela nem requisito: alvos, tabelas e identificadores são lidos
do que está em ``texto/``.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests import leitura_pdf
from tests.execucao import executar

RAIZ = Path(__file__).resolve().parent.parent
TEXTO = RAIZ / "texto"

pytestmark = pytest.mark.lento

ALVOS = sorted(str(p.relative_to(TEXTO)) for p in TEXTO.glob("*/main*.tex"))

# Ambientes que delimitam uma tabela com legenda. ``tabelacontinua`` é o da
# tabela que quebra de página, e leva o título como primeiro argumento.
_AMBIENTE = re.compile(r"\\begin\{(table\*?|longtable|tabelacontinua)\}(.*?)\\end\{\1\}", re.DOTALL)
_LINHA_IDENTIFICADA = re.compile(r"^[ \t]*((?:RNF|RF|RN|UC|R)\d+)[ \t]*&", re.MULTILINE)
_LEGENDA = re.compile(r"\\caption(?:\[[^\]]*\])?\{([^{}]*)\}")
_ENTRADA = re.compile(r"\\(?:input|include)\{([^}]+)\}")


@dataclass(frozen=True)
class Tabela:
    titulo: str
    linhas: tuple[str, ...]


def _sem_comentarios(tex: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*", "", linha) for linha in tex.splitlines())


def _fonte_completa(arquivo: Path, base: Path) -> str:
    """O alvo e tudo o que ele inclui, como um texto só."""
    tex = _sem_comentarios(arquivo.read_text(encoding="utf-8"))

    def incluir(achado: re.Match[str]) -> str:
        nome = achado.group(1)
        for candidato in (base / nome, base / f"{nome}.tex"):
            if candidato.is_file():
                return _fonte_completa(candidato, base)
        return achado.group(0)

    return _ENTRADA.sub(incluir, tex)


def _tabelas(tex: str) -> list[Tabela]:
    achadas = []
    for ambiente in _AMBIENTE.finditer(tex):
        nome, miolo = ambiente.group(1), ambiente.group(2)
        linhas = tuple(_LINHA_IDENTIFICADA.findall(miolo))
        if not linhas:
            continue
        if nome == "tabelacontinua":
            titulo = re.match(r"\s*\{([^{}]*)\}", miolo)
        else:
            titulo = _LEGENDA.search(miolo)
        assert titulo, f"tabela sem título legível, com as linhas {linhas}"
        achadas.append(Tabela(" ".join(titulo.group(1).split()), linhas))
    return achadas


@pytest.fixture(scope="module", params=ALVOS)
def alvo(request) -> tuple[Path, str]:
    """Compila o alvo e devolve o PDF e a fonte completa dele."""
    fonte = TEXTO / request.param
    pdf = leitura_pdf.compilar(fonte.parent, fonte.name)
    return pdf, _fonte_completa(fonte, fonte.parent)


def test_a_varredura_alcanca_os_alvos_e_as_tabelas():
    """Contraprova: varredura vazia faria os demais passarem no vácuo."""
    assert ALVOS, "nenhum main*.tex em texto/"
    linhas = {
        linha
        for nome in ALVOS
        for tabela in _tabelas(_fonte_completa(TEXTO / nome, (TEXTO / nome).parent))
        for linha in tabela.linhas
    }
    for prefixo in ("RF", "RNF", "RN", "R"):
        assert any(re.fullmatch(rf"{prefixo}\d+", linha) for linha in linhas), (
            f"nenhuma linha {prefixo} encontrada nas tabelas da fonte"
        )


def test_toda_linha_identificada_esta_numa_tabela_reconhecida():
    """Linha em ambiente que o teste não conhece ficaria sem guarda."""
    for nome in ALVOS:
        tex = _fonte_completa(TEXTO / nome, (TEXTO / nome).parent)
        soltas = _LINHA_IDENTIFICADA.findall(_AMBIENTE.sub("", tex))
        assert soltas == [], f"{nome}: linhas fora de tabela reconhecida: {soltas}"


def test_nenhum_conteudo_passa_da_altura_da_pagina(alvo: tuple[Path, str]):
    pdf, _ = alvo
    log = pdf.with_suffix(".log").read_text(encoding="utf-8", errors="replace")
    estouros = [linha for linha in log.splitlines() if linha.startswith("Overfull \\vbox")]
    assert estouros == [], f"{pdf.parent.name}/{pdf.name}: conteúdo além da folha: {estouros}"


def test_as_referencias_cruzadas_fecham(alvo: tuple[Path, str]):
    pdf, _ = alvo
    log = pdf.with_suffix(".log").read_text(encoding="utf-8", errors="replace")
    ruins = [
        linha
        for linha in log.splitlines()
        if re.search(r"Reference .* undefined|multiply.defined|multiply defined", linha)
    ]
    assert ruins == [], f"{pdf.parent.name}/{pdf.name}: {ruins}"


def _legenda(titulo: str) -> re.Pattern[str]:
    """A legenda na página, pelas primeiras palavras do título."""
    inicio_do_titulo = r"\s+".join(map(re.escape, titulo.split()[:4]))
    return re.compile(rf"^\s*Tabela\s+\d+\s*[.:–-]\s*{inicio_do_titulo}")


def _trecho_da_tabela(documento: str, titulo: str) -> str:
    """Da legenda da tabela até a fonte que vem abaixo da última parte dela."""
    linhas = documento.splitlines()
    legenda = _legenda(titulo)
    onde = [i for i, linha in enumerate(linhas) if legenda.search(linha) and ". ." not in linha]
    assert onde, f"legenda de '{titulo}' não encontrada no PDF"
    for fim in range(onde[-1], len(linhas)):
        if "Fonte:" in linhas[fim]:
            return "\n".join(linhas[onde[0] : fim + 1])
    pytest.fail(f"não há 'Fonte:' depois da tabela '{titulo}'")


def test_toda_linha_da_fonte_aparece_no_lugar_da_tabela(alvo: tuple[Path, str]):
    pdf, tex = alvo
    documento = leitura_pdf.texto(pdf)
    faltando = {}
    for tabela in _tabelas(tex):
        trecho = _trecho_da_tabela(documento, tabela.titulo)
        # Na tabela, o identificador abre a linha e é seguido do vão entre colunas.
        ausentes = [
            linha
            for linha in tabela.linhas
            if not re.search(rf"^\s*{linha}(?:\s{{2,}}|\s*$)", trecho, re.MULTILINE)
        ]
        if ausentes:
            faltando[tabela.titulo] = ausentes
    assert faltando == {}, f"{pdf.parent.name}/{pdf.name}: linhas que sumiram: {faltando}"


# --- Tabela que continua na página seguinte -----------------------------------
# Guia da UFOPA, 2.11 d, e IBGE, Normas de apresentação tabular, 3. ed., 8.3:
# título e cabeçalho em cada página; "continua" na primeira, "continuação" nas do
# meio e "conclusão" na última; traço de baixo e fonte só na última.
#
# A sonda tem três páginas porque o texto de hoje só chega a duas, e a indicação
# da página do meio ficaria sem prova.

LINHAS_DA_SONDA = 60
CABECALHO_DA_SONDA = ("Código", "Requisito")

SONDA_DO_ESTILO = {
    "ufopa-tcc": ("", ""),
    "curso-tcc": ("", "\\cursofim"),
    "sbc-tcc": ("", ""),
}


@pytest.fixture(scope="module", params=sorted(SONDA_DO_ESTILO))
def sonda(request, tmp_path_factory: pytest.TempPathFactory) -> Path:
    estilo = request.param
    destino = tmp_path_factory.mktemp(estilo)
    comum = TEXTO / "comum"
    for pacote in [*comum.glob("*.sty"), *(comum / "sbc").glob("*.sty")]:
        shutil.copy(pacote, destino)
    preambulo, fim = SONDA_DO_ESTILO[estilo]
    # Grupos de duas linhas: a folha sempre termina perto de um traço de grupo,
    # onde uma quebra mal posta deixa traço no pé ou traço dobrado no alto.
    linhas = "\n".join(
        (f"\\{'grupodatabela' if n == 1 else 'novogrupo'}{{Grupo {n}}}\n" if n % 2 else "")
        + f"RF{n:03d} & Uma linha de requisito sintético, só para ocupar a folha \\\\"
        for n in range(1, LINHAS_DA_SONDA + 1)
    )
    (destino / "sonda.tex").write_text(
        "\\documentclass[12pt,a4paper]{article}\n"
        f"\\usepackage{{{estilo}}}\n{preambulo}\n"
        "\\begin{document}\n"
        "\\listoftables\n"
        "\\begin{table}[H]\\caption{Legenda sintética comum}x\\end{table}\n"
        "Texto antes da Tabela~\\ref{tab:sonda}.\n"
        "\\begin{tabelacontinua}{Legenda sintética da sonda}{tab:sonda}"
        "{Elaborado pelo autor.}{@{}lp{0.7\\linewidth}@{}}"
        "{\\textbf{Código} & \\textbf{Requisito}}\n"
        f"{linhas}\n"
        "\\end{tabelacontinua}\n"
        f"Texto depois.\n{fim}\n\\end{{document}}\n",
        encoding="utf-8",
    )
    return leitura_pdf.compilar(destino, "sonda.tex")


_PONTOS_POR_PIXEL = 72 / 144
_PALAVRA_COM_ALTURA = re.compile(
    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="[\d.]+" yMax="[\d.]+">([^<]*)</word>'
)


def _tracos(pdf: Path, pagina: int, destino: Path) -> list[float]:
    """Altura, em pontos, dos traços horizontais que cruzam meia folha ou mais.

    O traço é um desenho, que o pdftotext não devolve: a página é rasterizada em
    tons de cinza e lida direto do PGM, sem biblioteca de imagem.
    """
    leitura_pdf.exige("pdftoppm")
    prefixo = destino / "pagina"
    executar(
        [
            "pdftoppm",
            "-gray",
            "-r",
            "144",
            "-f",
            str(pagina),
            "-l",
            str(pagina),
            "-singlefile",
            str(pdf),
            str(prefixo),
        ],
        exigir_sucesso=True,
    )
    bruto = prefixo.with_suffix(".pgm").read_bytes()
    cabecalho = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\s", bruto)
    assert cabecalho, "pdftoppm não devolveu um PGM de 8 bits"
    largura, altura = int(cabecalho.group(1)), int(cabecalho.group(2))
    pixels = bruto[cabecalho.end() :]
    escuro = re.compile(rb"[\x00-\xc8]{%d,}" % (largura // 2))
    tracos: list[float] = []
    for linha in range(altura):
        if escuro.search(pixels, linha * largura, (linha + 1) * largura):
            ponto = linha * _PONTOS_POR_PIXEL
            # Um traço grosso ocupa mais de uma linha de pixels: conta uma vez.
            if not tracos or ponto - tracos[-1] > 1.5:
                tracos.append(ponto)
    return tracos


def _tracos_dobrados(pdf: Path, titulo: str, destino: Path) -> dict[int, list[float]]:
    """Traços quase encostados: separação de grupo logo abaixo do cabeçalho."""
    dobrados = {}
    for n in _paginas_com_a_legenda(pdf, titulo):
        tracos = _tracos(pdf, n, destino)
        juntos = [b for a, b in zip(tracos, tracos[1:], strict=False) if b - a < 9]
        if juntos:
            dobrados[n] = juntos
    return dobrados


def _ultima_linha_identificada(pdf: Path, pagina: int) -> float:
    bruto = executar(
        ["pdftotext", "-bbox", "-f", str(pagina), "-l", str(pagina), str(pdf), "-"],
        exigir_sucesso=True,
    ).stdout
    alturas = [
        float(y0)
        for x0, y0, palavra in _PALAVRA_COM_ALTURA.findall(bruto)
        if re.fullmatch(r"(?:RNF|RF|RN|UC|R)\d+", palavra) and float(x0) < 160
    ]
    assert alturas, f"página {pagina} da tabela sem nenhuma linha identificada"
    return max(alturas)


def _paginas_com_a_legenda(pdf: Path, titulo: str) -> list[int]:
    legenda = _legenda(titulo)
    paginas = [
        n
        for n in range(1, leitura_pdf.paginas(pdf) + 1)
        if any(
            legenda.search(linha) and ". ." not in linha
            for linha in leitura_pdf.texto_da_pagina(pdf, n).splitlines()
        )
    ]
    assert paginas, f"legenda de '{titulo}' não encontrada"
    return paginas


def _tracos_no_pe(pdf: Path, titulo: str, destino: Path) -> dict[int, list[float]]:
    """Traços abaixo da última linha nas páginas em que a tabela é interrompida."""
    paginas = _paginas_com_a_legenda(pdf, titulo)
    # A conclusão também traz linha: fonte sozinha na folha não é tabela.
    _ultima_linha_identificada(pdf, paginas[-1])
    sobras = {}
    for n in paginas[:-1]:
        tracos = _tracos(pdf, n, destino)
        assert tracos, f"página {n}: nenhum traço, a leitura da imagem falhou"
        abaixo = [y for y in tracos if y > _ultima_linha_identificada(pdf, n)]
        if abaixo:
            sobras[n] = abaixo
    return sobras


def test_pagina_interrompida_nao_leva_traco_embaixo(alvo: tuple[Path, str], tmp_path: Path):
    """IBGE 8.3 d: o traço de baixo só sai na página da última linha."""
    pdf, tex = alvo
    for tabela in _tabelas(tex):
        sobras = _tracos_no_pe(pdf, tabela.titulo, tmp_path)
        assert sobras == {}, f"{pdf.parent.name}/{pdf.name}, '{tabela.titulo}': {sobras}"


def test_a_sonda_nao_leva_traco_embaixo_na_pagina_interrompida(sonda: Path, tmp_path: Path):
    sobras = _tracos_no_pe(sonda, "Legenda sintética da sonda", tmp_path)
    assert sobras == {}, sobras


def test_nenhum_traco_sai_dobrado(alvo: tuple[Path, str], tmp_path: Path):
    pdf, tex = alvo
    for tabela in _tabelas(tex):
        dobrados = _tracos_dobrados(pdf, tabela.titulo, tmp_path)
        assert dobrados == {}, f"{pdf.parent.name}/{pdf.name}, '{tabela.titulo}': {dobrados}"


def test_a_sonda_nao_leva_traco_dobrado(sonda: Path, tmp_path: Path):
    dobrados = _tracos_dobrados(sonda, "Legenda sintética da sonda", tmp_path)
    assert dobrados == {}, dobrados


def _paginas_da_tabela(pdf: Path) -> list[str]:
    paginas = [leitura_pdf.texto_da_pagina(pdf, n) for n in range(1, leitura_pdf.paginas(pdf) + 1)]
    return [pagina for pagina in paginas if re.search(r"^\s*RF\d{3}\s", pagina, re.MULTILINE)]


def test_a_tabela_que_continua_segue_o_ibge(sonda: Path):
    paginas = _paginas_da_tabela(sonda)
    assert len(paginas) == 3, f"a sonda deveria ocupar três páginas, ocupa {len(paginas)}"
    for pagina, indicacao in zip(paginas, ("continua", "continuação", "conclusão"), strict=True):
        corrida = " ".join(pagina.split())
        assert re.search(r"Tabela 2\s*[.:] Legenda sintética da sonda", corrida), corrida[:200]
        assert f"({indicacao})" in corrida, f"falta '({indicacao})': {corrida[:200]}"
        assert all(palavra in corrida for palavra in CABECALHO_DA_SONDA), corrida[:200]
    fontes = ["Fonte: Elaborado pelo autor." in pagina for pagina in paginas]
    assert fontes == [False, False, True], f"a fonte só sai na conclusão: {fontes}"


def test_a_tabela_que_continua_nao_perde_linha_e_entra_uma_vez_na_lista(sonda: Path):
    documento = leitura_pdf.texto(sonda)
    impressas = re.findall(r"^\s*RF(\d{3})\s", documento, re.MULTILINE)
    assert impressas == [f"{n:03d}" for n in range(1, LINHAS_DA_SONDA + 1)]
    assert "Texto antes da Tabela 2." in " ".join(documento.split())
    # Título repetido em cada página não pode virar entrada repetida na lista.
    lista = sonda.with_suffix(".lot").read_text(encoding="utf-8")
    assert lista.count("Legenda sintética da sonda") == 1, lista
    log = sonda.with_suffix(".log").read_text(encoding="utf-8", errors="replace")
    assert "Overfull \\vbox" not in log


_PALAVRA = re.compile(r'<word xMin="([\d.]+)"[^>]*?xMax="([\d.]+)"[^>]*>([^<]*)</word>')


def test_a_legenda_da_tabela_continua_e_igual_as_das_demais(sonda: Path):
    """Mesmo separador, mesma fonte e mesmo corpo que a tabela comum do layout.

    O longtable monta a legenda por caminho próprio, que o estilo da SBC não
    alcança: ela saía com outro separador e sem o negrito.
    """
    bruto = executar(["pdftotext", "-bbox", str(sonda), "-"], exigir_sucesso=True).stdout
    palavras = [(float(x1) - float(x0), texto) for x0, x1, texto in _PALAVRA.findall(bruto)]
    # Legenda é "Tabela", o número com o separador e o título, nessa ordem.
    legendas = [
        (numero[1][-1], titulo[0])
        for rotulo, numero, titulo in zip(palavras, palavras[1:], palavras[2:], strict=False)
        if rotulo[1] == "Tabela" and titulo[1] == "Legenda"
    ]
    assert len(legendas) == 4, f"esperadas a legenda comum e a das três páginas: {legendas}"
    separadores = {separador for separador, _ in legendas}
    assert len(separadores) == 1, f"separadores diferentes: {separadores}"
    larguras = [largura for _, largura in legendas]
    assert max(larguras) - min(larguras) < 0.1, f"fonte ou corpo diferentes: {larguras}"
