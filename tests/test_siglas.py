"""Guarda do manifesto, da geração e da conformidade das siglas no texto.

FONTE ÚNICA. Cada sigla utilizada no texto do TCC é declarada uma única vez
em ``scripts/siglas.py``, com sua forma por extenso. Desse manifesto deriva a
lista pré-textual gerada em ``texto/comum/siglas-lista.tex`` por
``scripts/gerar_siglas.py``, incluída no alvo tradicional do guia da UFOPA
(``texto/tcc1/main.tex``).

O que esta guarda verifica:

1. **Integridade do manifesto:** chaves únicas, forma por extenso não vazia,
   exceções com motivo explícito, ausência de interseção entre siglas e
   exceções, reutilização de ``GUIA_CITACAO_ABNT`` de ``scripts/normas_ufopa.py``
   e uso efetivo no texto de toda sigla listada (guia, §3.2.9.3).
2. **Frescor do gerado:** ``texto/comum/siglas-lista.tex`` existe, é idêntico
   ao que ``scripts/gerar_siglas.py`` produz, tem pontuação limpa e lista as
   siglas em ordem alfabética, sem números de página.
3. **Posicionamento nos layouts:** o alvo do SIBI (``texto/tcc1/main.tex``)
   inclui ``\\ufopalistasiglas`` após ``\\ufopaabstract`` e antes de
   ``\\ufopasumario`` (guia, §3.2), sem ``singlespace`` (guia, PDF p. 37); os
   alvos em formato de artigo (``main-sbc.tex`` e ``main-curso.tex``) não
   incluem a lista (§3.3).
4. **Conformidade no texto em ordem de leitura:** lendo ``texto/tcc1/main.tex``
   na ordem exata dos ``\\input`` e dos ``\\includegraphics`` (pelas fontes
   versionadas em ``docs/arquitetura/``), toda sigla em caixa alta pertence ao
   manifesto ou às exceções justificadas, e sua primeira menção visível traz a
   forma por extenso seguida da sigla entre parênteses (§2.8).
5. **Códigos do projeto antes da definição:** códigos (R1–R8, RN, RF, RNF, UC,
   A1–A8) citados antes da tabela/figura/subseção que os define precisam trazer
   um ponteiro ``\\ref`` para ela na primeira menção.
"""

from __future__ import annotations

import html
import importlib
import re
import xml.etree.ElementTree as ET
from functools import cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ALVO_GERADO = RAIZ / "texto" / "comum" / "siglas-lista.tex"
UFOPA_STY = RAIZ / "texto" / "comum" / "ufopa-tcc.sty"
MAIN_SIBI = RAIZ / "texto" / "tcc1" / "main.tex"
MAIN_SBC = RAIZ / "texto" / "tcc1" / "main-sbc.tex"
MAIN_CURSO = RAIZ / "texto" / "tcc1" / "main-curso.tex"
ARQUITETURA_DRAWIO = RAIZ / "docs" / "arquitetura" / "arquitetura.drawio"

# Arquivos incluídos via \input cujo conteúdo não faz parte do corpo textual
# para conferência de primeira menção (a própria lista e macros de contagem).
INPUTS_IGNORADOS = {"siglas-lista", "requisitos-contagem"}

# Comandos cujos argumentos não aparecem como prosa visível na leitura final
# (rótulos, referências cruzadas, citações bibliográficas e comandos de inclusão)
# ou são bilhetes editoriais suprimidos no modo limpo (\pendente).
# Nota: `\url` NÃO entra aqui porque imprime o endereço visivelmente no PDF.
COMANDOS_ARGUMENTO_OPACO = (
    "pendente",
    "label",
    "ref",
    "pageref",
    "autoref",
    "eqref",
    "cite",
    "textcite",
    "citaautor",
    "parencite",
    "citeonline",
    "input",
    "include",
    "includegraphics",
    "addbibresource",
    "bibliography",
    "bibliographystyle",
    "begin",
    "end",
)

# Extrai tokens em caixa alta (2+ maiúsculas, ou letra + @número como P@10,
# ou letra + dígito como C4/A4), aceitando sufixos como @20, -256 ou /ME.
PADRAO_CAIXA_ALTA = re.compile(
    r"(?<![\\A-Za-zÀ-ú0-9])"
    r"([A-ZÀ-Ú]{2,}(?:[0-9]+|@[0-9]+|-[0-9]+|/[A-ZÀ-Ú]{2,})*"
    r"|[A-ZÀ-Ú]@[0-9]+"
    r"|[A-ZÀ-Ú][0-9]+)"
    r"(?![A-Za-zÀ-ú0-9])"
)

# Códigos internos do projeto (R1–R8, A1–A8, RNxx, RFxx, RNFxx, UCxx).
PADRAO_CODIGO_PROJETO = re.compile(
    r"(?<![\\A-Za-zÀ-ú0-9])"
    r"(?<!papel sulfite )"
    r"((?:R|A)[1-8]|RN\d{2}|RF\d{2}|RNF\d{2}|UC\d{2})"
    r"(?![A-Za-zÀ-ú0-9])"
)

# Mapeamento de prefixo de código → rótulos aceitos como definição no texto.
ANCORAS_DEFINICAO: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"^R[1-8]$"), ("tab:resultados-esperados",)),
    (re.compile(r"^RN\d{2}$"), ("tab:regras-de-negocio",)),
    (re.compile(r"^RF\d{2}$"), ("tab:rf-essenciais",)),
    (re.compile(r"^RNF\d{2}$"), ("tab:rnf-essenciais",)),
    (re.compile(r"^UC\d{2}$"), ("fig:casos-de-uso",)),
    (re.compile(r"^A[1-8]$"), ("tab:decisoes-abertas", "subsec:decisoes-abertas")),
)


def _carregar_siglas():
    return importlib.import_module("scripts.siglas")


def _carregar_gerador():
    return importlib.import_module("scripts.gerar_siglas")


@cache
def _textos_figuras_drawio() -> dict[str, str]:
    """Lê os textos de cada página de ``arquitetura.drawio`` sem depender de poppler."""
    gerar_figuras = importlib.import_module("scripts.gerar_figuras")
    raiz_xml = ET.fromstring(ARQUITETURA_DRAWIO.read_text(encoding="utf-8"))
    diagramas = raiz_xml.findall(".//diagram")
    mapa: dict[str, str] = {}
    for pagina, nome_pdf in gerar_figuras.PAGINAS.items():
        if pagina - 1 >= len(diagramas):
            continue
        pedacos: list[str] = []
        for elem in diagramas[pagina - 1].iter():
            for atributo in ("value", "label"):
                bruto = elem.attrib.get(atributo)
                if not bruto:
                    continue
                limpo = html.unescape(bruto)
                limpo = re.sub(r"<[^>]+>", " ", limpo)
                limpo = " ".join(limpo.split())
                if limpo:
                    pedacos.append(limpo)
        mapa[f"figuras/{nome_pdf}"] = "\n".join(pedacos)
    return mapa


def _injetar_texto_de_figuras(texto: str) -> str:
    """Substitui ``\\includegraphics{figuras/...}`` pelo texto da fonte versionada."""
    textos_figuras = _textos_figuras_drawio()

    def _trocar(casamento: re.Match[str]) -> str:
        caminho = casamento.group(1).strip()
        if caminho in textos_figuras:
            return f"\n{textos_figuras[caminho]}\n"
        return casamento.group(0)

    return re.sub(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", _trocar, texto)


def _sem_comentarios(texto: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*", "", linha) for linha in texto.splitlines())


def _consumir_grupo_delimitado(texto: str, inicio: int, abre: str, fecha: str) -> int | None:
    """Avança além de um par equilibrado ``abre...fecha`` a partir de ``inicio``."""
    n = len(texto)
    if inicio >= n or texto[inicio] != abre:
        return None
    profundidade = 1
    pos = inicio + 1
    while pos < n and profundidade > 0:
        ch = texto[pos]
        if ch == "\\" and pos + 1 < n:
            pos += 2
            continue
        if ch == abre:
            profundidade += 1
        elif ch == fecha:
            profundidade -= 1
        pos += 1
    return pos


def _remover_comandos(texto: str, comandos: tuple[str, ...]) -> str:
    """Remove ``\\cmd[opc]{arg}`` preservando saltos de linha no texto."""
    padrao = re.compile(r"\\(" + "|".join(comandos) + r")\b")
    saida: list[str] = []
    pos = 0
    n = len(texto)
    while pos < n:
        m = padrao.search(texto, pos)
        if m is None:
            saida.append(texto[pos:])
            break
        saida.append(texto[pos : m.start()])
        cmd = m.group(1)
        cursor = m.end()
        while cursor < n and texto[cursor] in " \t":
            cursor += 1
        while cursor < n and texto[cursor] == "[":
            fim_opc = _consumir_grupo_delimitado(texto, cursor, "[", "]")
            if fim_opc is None:
                break
            cursor = fim_opc
            while cursor < n and texto[cursor] in " \t":
                cursor += 1
        if cursor < n and texto[cursor] == "{":
            fim_arg = _consumir_grupo_delimitado(texto, cursor, "{", "}")
            if fim_arg is not None:
                cursor = fim_arg
                # Em \begin{tabularx}{largura}{espec} e similares, remover também
                # largura e especificação de colunas para não confundir `lXXl` com sigla.
                if cmd == "begin":
                    while cursor < n:
                        tmp = cursor
                        while tmp < n and texto[tmp] in " \t":
                            tmp += 1
                        if tmp < n and texto[tmp] == "{":
                            fim_extra = _consumir_grupo_delimitado(texto, tmp, "{", "}")
                            if fim_extra is not None:
                                cursor = fim_extra
                                continue
                        break
        quebras = texto[m.start() : cursor].count("\n")
        saida.append("\n" * quebras + " ")
        pos = cursor
    return "".join(saida)


def _limpar_para_texto_visivel(texto: str) -> str:
    """Extrai apenas o texto visível em prosa/tabelas/figuras, ignorando marcação opaca."""
    limpo = _sem_comentarios(texto)
    limpo = _injetar_texto_de_figuras(limpo)
    # Remove \hyperref[rotulo] mantendo o texto visível {conteudo}.
    limpo = re.sub(r"\\hyperref\[[^\]]*\]", " ", limpo)
    # Em \href{url}{texto}, descarta {url} e mantém {texto}.
    limpo = re.sub(r"\\href\{[^}]*\}", " ", limpo)
    # Descarta caminhos dentro de \code{...} (contêm '/'), mantendo o restante.
    limpo = re.sub(r"\\code\{[^}]*/[^}]*\}", " ", limpo)
    limpo = _remover_comandos(limpo, COMANDOS_ARGUMENTO_OPACO)
    return limpo


def _limpar_preservando_refs(texto: str) -> str:
    """Remove comentários e \\pendente{}, mantendo \\ref, \\label e texto de figuras."""
    limpo = _sem_comentarios(texto)
    limpo = _remover_comandos(limpo, ("pendente",))
    limpo = _injetar_texto_de_figuras(limpo)
    return limpo


def _expandir_inputs(
    arquivo: Path, *, inicio_documento: bool = False, raiz_doc: Path | None = None
) -> list[tuple[str, str]]:
    """Lê ``arquivo`` expandindo ``\\input{...}`` na ordem de inclusão."""
    bruto = _sem_comentarios(arquivo.read_text(encoding="utf-8"))
    if inicio_documento and r"\begin{document}" in bruto:
        bruto = bruto.split(r"\begin{document}", 1)[1]
    base = raiz_doc or arquivo.parent
    partes: list[tuple[str, str]] = []
    pos = 0
    for m in re.finditer(r"\\input\{([^}]+)\}", bruto):
        trecho = bruto[pos : m.start()]
        if trecho:
            partes.append((arquivo.relative_to(RAIZ).as_posix(), trecho))
        alvo_nome = m.group(1).strip()
        if alvo_nome not in INPUTS_IGNORADOS:
            alvo = base / (alvo_nome if alvo_nome.endswith(".tex") else f"{alvo_nome}.tex")
            if alvo.is_file():
                partes.extend(_expandir_inputs(alvo, inicio_documento=False, raiz_doc=base))
        pos = m.end()
    restante = bruto[pos:]
    if restante:
        partes.append((arquivo.relative_to(RAIZ).as_posix(), restante))
    return partes


def _normalizar_para_comparacao(texto: str) -> str:
    """Normaliza formatação LaTeX leve e espaços para comparar forma por extenso."""
    t = re.sub(r"\\(?:textit|emph|textbf)\{([^}]*)\}", r"\1", texto)
    t = t.replace("~", " ").replace(r"\,", " ")
    t = re.sub(r"\s+", " ", t).strip()
    return t.casefold()


def _e_codigo_de_projeto(token: str, contexto_antes: str) -> bool:
    return bool(
        re.fullmatch(r"(?:R|A)[1-8]|RN\d{2}|RF\d{2}|RNF\d{2}|UC\d{2}", token)
        and not (token == "A4" and contexto_antes.rstrip().endswith("papel sulfite"))
    )


def _primeira_mencao_expandida(texto_visivel: str, sigla: str, extenso: str) -> tuple[bool, str]:
    """Confere se a primeira menção visível de ``sigla`` vem precedida de ``extenso (SIGLA)``."""
    normalizado = _normalizar_para_comparacao(texto_visivel)
    extenso_norm = _normalizar_para_comparacao(extenso)
    sigla_norm = sigla.casefold()
    padrao_token = re.compile(rf"(?<![a-zà-ú0-9]){re.escape(sigla_norm)}(?![a-zà-ú0-9])")
    m = padrao_token.search(normalizado)
    if m is None:
        return False, "sigla não encontrada no texto"

    # Exige que a primeira menção esteja entre parênteses, admitindo numeral
    # romano logo após a sigla (caso de `Trabalho de Conclusão de Curso (TCC II)`).
    inicio_token = m.start()
    fim_token = m.end()
    depois = normalizado[fim_token:]
    if not re.match(r"^(?:\s+[ivx]+)?\)", depois):
        trecho = normalizado[max(0, inicio_token - 45) : min(len(normalizado), fim_token + 25)]
        return False, f"primeira menção não está entre parênteses: ...{trecho}..."

    antes = normalizado[:inicio_token]
    if not antes.endswith("("):
        trecho = normalizado[max(0, inicio_token - 45) : min(len(normalizado), fim_token + 25)]
        return False, f"primeira menção não abre parênteses antes da sigla: ...{trecho}..."

    antes_paren = antes[:-1].rstrip()
    if not antes_paren.endswith(extenso_norm):
        trecho = normalizado[max(0, inicio_token - 65) : min(len(normalizado), fim_token + 25)]
        return False, (
            f"primeira menção não traz '{extenso}' imediatamente antes de '({sigla})': "
            f"...{trecho}..."
        )
    return True, ""


def _ancoras_do_codigo(codigo: str) -> tuple[str, ...]:
    for padrao, ancoras in ANCORAS_DEFINICAO:
        if padrao.match(codigo):
            return ancoras
    return ()


def _sentenca_do_indice(texto: str, indice: int) -> str:
    """Extrai a sentença que contém ``indice``, preservando abreviações como ``art.``."""
    delimitador = re.compile(r"(?<!\bart)(?<!\d)\.(?:\s|$)|\n\s*\n")
    inicio = 0
    for m in delimitador.finditer(texto, 0, indice):
        inicio = m.end()
    fim_m = delimitador.search(texto, indice)
    fim = fim_m.start() if fim_m else len(texto)
    return texto[inicio:fim]


def _posicoes_ancoras(texto_com_refs: str) -> dict[str, int]:
    """Mapeia cada ``\\label`` à posição do bloco que o define (figure/table ou próprio label)."""
    pos_definicao: dict[str, int] = {}
    for m in re.finditer(r"\\label\{([^}]+)\}", texto_com_refs):
        rotulo = m.group(1)
        pos = m.start()
        inicio_amb = max(
            texto_com_refs.rfind(r"\begin{figure}", 0, pos),
            texto_com_refs.rfind(r"\begin{table}", 0, pos),
        )
        if inicio_amb != -1:
            fim_amb = min(
                (
                    p
                    for p in (
                        texto_com_refs.find(r"\end{figure}", inicio_amb),
                        texto_com_refs.find(r"\end{table}", inicio_amb),
                    )
                    if p != -1
                ),
                default=-1,
            )
            if fim_amb == -1 or pos < fim_amb:
                pos = inicio_amb
        pos_definicao.setdefault(rotulo, pos)
    return pos_definicao


def _verificar_codigos_antes_da_definicao(texto_com_refs: str) -> list[str]:
    """Verifica que código citado antes de sua definição carrega ``\\ref`` na primeira menção."""
    pos_definicao = _posicoes_ancoras(texto_com_refs)

    violacoes: list[str] = []
    vistos: set[str] = set()
    for m in PADRAO_CODIGO_PROJETO.finditer(texto_com_refs):
        codigo = m.group(1)
        if codigo in vistos:
            continue
        vistos.add(codigo)
        ancoras = _ancoras_do_codigo(codigo)
        if not ancoras:
            continue
        posicoes_ancora = [pos_definicao[a] for a in ancoras if a in pos_definicao]
        if posicoes_ancora and m.start() >= min(posicoes_ancora):
            continue
        sentenca = _sentenca_do_indice(texto_com_refs, m.start())
        refs_na_sentenca = set(re.findall(r"\\ref\{([^}]+)\}", sentenca))
        if not (refs_na_sentenca & set(ancoras)):
            violacoes.append(
                f"{codigo} aparece antes de {ancoras} sem ponteiro \\ref na sentença: "
                f"{' '.join(sentenca.split())[:110]}"
            )
    return violacoes


# --- Integridade do manifesto -------------------------------------------------


def test_manifesto_tem_siglas_validas_e_chaves_unicas():
    """Cada sigla deve ser declarada uma vez, com forma por extenso não vazia."""
    siglas = _carregar_siglas()
    assert siglas.TODAS, "manifesto de siglas está vazio"
    chaves = [s.sigla for s in siglas.TODAS]
    duplicadas = {c for c in chaves if chaves.count(c) > 1}
    assert duplicadas == set(), f"siglas duplicadas no manifesto: {sorted(duplicadas)}"
    sem_extenso = [s.sigla for s in siglas.TODAS if not s.extenso.strip()]
    assert sem_extenso == [], f"siglas sem forma por extenso: {sem_extenso}"


def test_excecoes_tem_motivo_e_nao_colidem_com_manifesto():
    """Toda exceção precisa de justificativa explícita e não pode duplicar sigla do manifesto."""
    siglas = _carregar_siglas()
    sem_motivo = [e.termo for e in siglas.EXCECOES if not e.motivo.strip()]
    assert sem_motivo == [], f"exceções sem motivo declarado: {sem_motivo}"
    conflitos = {s.sigla for s in siglas.TODAS} & {e.termo for e in siglas.EXCECOES}
    assert conflitos == set(), f"termos em SIGLAS e EXCECOES ao mesmo tempo: {sorted(conflitos)}"


def test_manifesto_reaproveita_citacao_de_normas_e_titulo_unico():
    """FONTE ÚNICA: ``GUIA_CITACAO_ABNT`` vem de ``scripts/normas_ufopa.py`` sem repetição."""
    siglas = _carregar_siglas()
    assert not hasattr(siglas, "GUIA_CITACAO_ABNT"), (
        "GUIA_CITACAO_ABNT não deve ser repetida em scripts/siglas.py; "
        "importe de scripts/normas_ufopa.py"
    )
    assert hasattr(siglas, "TITULO_LISTA"), "TITULO_LISTA deve viver em scripts/siglas.py"
    assert siglas.TITULO_LISTA.strip()


def test_toda_sigla_do_manifesto_aparece_no_texto():
    """Guia da UFOPA (§3.2.9.3): a lista contém apenas siglas utilizadas no texto."""
    siglas = _carregar_siglas()
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)
    texto_visivel = "\n".join(_limpar_para_texto_visivel(t) for _, t in partes)
    ausentes = [
        s.sigla
        for s in siglas.TODAS
        if not re.search(
            rf"(?<![\\A-Za-zÀ-ú0-9]){re.escape(s.sigla)}(?![A-Za-zÀ-ú0-9])", texto_visivel
        )
    ]
    assert ausentes == [], (
        f"siglas no manifesto que não aparecem no texto: {ausentes}. "
        "Remova do manifesto ou confira o texto."
    )


# --- Frescor do arquivo gerado e posicionamento nos layouts -------------------


def test_lista_gerada_esta_atualizada():
    """O arquivo gerado em disco deve ser idêntico ao que o manifesto produz."""
    gerador = _carregar_gerador()
    assert set(gerador.ALVOS) == {"texto/comum/siglas-lista.tex"}
    assert ALVO_GERADO.is_file(), (
        f"{ALVO_GERADO.relative_to(RAIZ)} não existe. Rode `python scripts/gerar_siglas.py`."
    )
    gerado = gerador.gerar_tex()
    assert ALVO_GERADO.read_text(encoding="utf-8") == gerado, (
        f"{ALVO_GERADO.relative_to(RAIZ)} divergiu de scripts/siglas.py. "
        "Não edite à mão: ajuste o manifesto e rode `python scripts/gerar_siglas.py`."
    )
    cabecalho = "\n".join(linha for linha in gerado.splitlines() if linha.startswith("%"))
    assert ". (" not in cabecalho and ".." not in cabecalho, (
        f"pontuação redundante no cabeçalho gerado:\n{cabecalho}"
    )


def test_lista_gerada_esta_em_ordem_alfabetica_e_sem_pagina():
    """Guia da UFOPA (§3.2.9.3): relação alfabética, sem números de página."""
    siglas = _carregar_siglas()
    gerador = _carregar_gerador()
    tex = gerador.gerar_tex()
    ordenadas = sorted((s.sigla for s in siglas.TODAS), key=str.casefold)
    posicoes = [tex.index(f"{sigla} &") for sigla in ordenadas]
    assert posicoes == sorted(posicoes), "lista gerada não está em ordem alfabética"
    assert "p." not in tex and "pageref" not in tex


def test_ufopa_sty_define_lista_de_siglas_conforme_guia():
    """Título centralizado sem número (§2.5.1), sem número de página (§2.6) e em espaço 1,5."""
    siglas = _carregar_siglas()
    titulo = getattr(siglas, "TITULO_LISTA", "LISTA DE ABREVIATURAS E SIGLAS")
    conteudo = UFOPA_STY.read_text(encoding="utf-8")
    assert r"\newcommand{\ufopalistasiglas}" in conteudo
    bloco = conteudo.split(r"\newcommand{\ufopalistasiglas}", 1)[1].split(r"\newcommand", 1)[0]
    assert titulo in bloco
    assert r"\thispagestyle{empty}" in bloco
    assert "singlespace" not in bloco, (
        "a lista de siglas usa o espaçamento 1,5 global (guia, PDF p. 37), sem singlespace"
    )
    assert r"\input{siglas-lista}" in bloco
    assert r"\clearpage" in bloco


def test_posicionamento_nos_tres_alvos():
    """Guia (§3.2 e §3.3): presente entre abstract e sumário no SIBI; ausente nos artigos."""
    sibi = _sem_comentarios(MAIN_SIBI.read_text(encoding="utf-8"))
    assert r"\ufopalistasiglas" in sibi, "texto/tcc1/main.tex deve incluir \\ufopalistasiglas"
    pos_abs = sibi.index(r"\ufopaabstract")
    pos_sig = sibi.index(r"\ufopalistasiglas")
    pos_sum = sibi.index(r"\ufopasumario")
    assert pos_abs < pos_sig < pos_sum, (
        "\\ufopalistasiglas deve vir depois de \\ufopaabstract e antes de \\ufopasumario"
    )

    sbc = _sem_comentarios(MAIN_SBC.read_text(encoding="utf-8"))
    curso = _sem_comentarios(MAIN_CURSO.read_text(encoding="utf-8"))
    assert r"\ufopalistasiglas" not in sbc, "alvo SBC é artigo (§3.3) e não leva lista de siglas"
    assert r"\ufopalistasiglas" not in curso, (
        "alvo do curso é artigo (§3.3) e não leva lista de siglas"
    )


# --- Conformidade no texto em ordem de leitura --------------------------------


def test_toda_sigla_em_caixa_alta_esta_no_manifesto_ou_excecoes():
    """Nenhuma sigla em caixa alta pode surgir no texto sem declaração ou exceção."""
    siglas = _carregar_siglas()
    conhecidas = {s.sigla for s in siglas.TODAS}
    excecoes = {e.termo for e in siglas.EXCECOES}
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)

    desconhecidas: list[str] = []
    for arquivo, trecho in partes:
        visivel = _limpar_para_texto_visivel(trecho)
        for m in PADRAO_CAIXA_ALTA.finditer(visivel):
            token = m.group(1)
            contexto = visivel[max(0, m.start() - 25) : m.start()]
            if _e_codigo_de_projeto(token, contexto):
                continue
            if token not in conhecidas and token not in excecoes:
                linha = visivel[: m.start()].count("\n") + 1
                desconhecidas.append(f"{arquivo}:{linha}: {token}")

    assert desconhecidas == [], (
        "siglas em caixa alta fora do manifesto e das exceções:\n  " + "\n  ".join(desconhecidas)
    )


def test_primeira_mencao_visivel_traz_forma_por_extenso():
    """Guia (§2.8): na primeira menção visível, toda sigla vem como `Extenso (SIGLA)`."""
    siglas = _carregar_siglas()
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)
    texto_visivel = "\n".join(_limpar_para_texto_visivel(t) for _, t in partes)

    violacoes: list[str] = []
    for entry in siglas.TODAS:
        ok, motivo = _primeira_mencao_expandida(texto_visivel, entry.sigla, entry.extenso)
        if not ok:
            violacoes.append(f"{entry.sigla}: {motivo}")

    assert violacoes == [], (
        "siglas sem forma por extenso na primeira menção visível:\n  " + "\n  ".join(violacoes)
    )


def test_codigos_do_projeto_antes_da_definicao_apontam_para_tabela():
    """Códigos citados antes da tabela/figura que os define trazem ``\\ref`` na primeira menção."""
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)
    texto_com_refs = "\n".join(_limpar_preservando_refs(t) for _, t in partes)
    violacoes = _verificar_codigos_antes_da_definicao(texto_com_refs)
    assert violacoes == [], (
        "código(s) do projeto sem ponteiro \\ref para a definição na primeira menção:\n  "
        + "\n  ".join(violacoes)
    )


# --- Contraprovas dos verificadores -------------------------------------------


def test_contraprova_extrator_ignora_comentarios_comandos_opacos_e_pendente():
    amostra = (
        "% COMENTARIO COM XYZ\n"
        r"\pendente{Nota interna com ETP e TR e \code{TCC/papers/}}"
        "\n"
        r"Ver seção~\ref{sec:XYZ} \label{tab:ABC} \cite{silva2024FOO}."
        "\n"
        r"Consultar \url{https://exemplo.br/README.md} e \href{https://x.br/QWE}{texto}."
        "\n"
        r"\begin{tabularx}{\textwidth}{@{}lXXl@{}} item & \end{tabularx}"
        "\n"
        r"O Portal Nacional de Contratações Públicas (PNCP) publica dados."
    )
    visivel = _limpar_para_texto_visivel(amostra)
    achados = [m.group(1) for m in PADRAO_CAIXA_ALTA.finditer(visivel)]
    assert achados == ["README", "PNCP"]


def test_contraprova_primeira_mencao_rejeita_sigla_solta_e_aceita_expandida():
    ok, _ = _primeira_mencao_expandida(
        "Consultada a interface de programação de aplicações (API) do portal. A API responde.",
        "API",
        "Interface de programação de aplicações",
    )
    assert ok

    falhou, _ = _primeira_mencao_expandida(
        "A API responde primeiro. Depois interface de programação de aplicações (API).",
        "API",
        "Interface de programação de aplicações",
    )
    assert not falhou


def test_contraprova_codigos_detectam_mencao_precoce_sem_ref():
    sem_ref = (
        "No R1 a medição usa precisão nos dez primeiros resultados.\n"
        r"\begin{table}\label{tab:resultados-esperados} R1 & desc \end{table}"
    )
    assert _verificar_codigos_antes_da_definicao(sem_ref)

    com_ref = (
        r"No R1 (Tabela~\ref{tab:resultados-esperados}), a medição usa precisão."
        "\n"
        r"\begin{table}\label{tab:resultados-esperados} R1 & desc \end{table}"
    )
    assert _verificar_codigos_antes_da_definicao(com_ref) == []
