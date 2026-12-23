"""Guarda do manifesto, da geração e da conformidade das siglas no texto.

FONTE ÚNICA. Cada sigla utilizada no texto do TCC é declarada uma única vez
em ``scripts/siglas.py``, com sua forma por extenso. Desse manifesto deriva a
lista pré-textual gerada em ``texto/comum/siglas-lista.tex`` por
``scripts/gerar_siglas.py``, incluída no alvo tradicional do guia da UFOPA
(``texto/tcc1/main.tex``).

O que esta guarda verifica:

1. **Integridade do manifesto:** chaves únicas, forma por extenso não vazia,
   exceções com motivo explícito, ausência de interseção entre siglas e
   exceções, reutilização de ``GUIA_CITACAO_ABNT`` de ``scripts/normas_ufopa.py``,
   uso efetivo no texto de toda sigla listada (guia, §3.2.9.3) e presença real
   no texto de toda exceção declarada.
2. **Frescor do gerado:** ``texto/comum/siglas-lista.tex`` existe, é idêntico
   ao que ``scripts/gerar_siglas.py`` produz, tem pontuação limpa e lista as
   siglas em ordem alfabética, sem números de página.
3. **Posicionamento nos layouts:** o alvo do SIBI (``texto/tcc1/main.tex``)
   inclui ``\\ufopalistasiglas`` após ``\\ufopaabstract`` (e após listas de
   figuras/tabelas, se houver, NBR 14724) e antes de ``\\ufopasumario`` (guia,
   §3.2), sem ``singlespace`` (guia, PDF p. 37); os alvos em formato de artigo
   (``main-sbc.tex`` e ``main-curso.tex``) não incluem a lista (§3.3).
4. **Conformidade no texto em ordem de leitura:** lendo ``texto/tcc1/main.tex``
   desde os metadados visíveis do preâmbulo até a última seção na ordem exata
   dos ``\\input`` e dos ``\\includegraphics`` (pelas fontes versionadas em
   ``docs/arquitetura/``), bem como os resumos de ``main-sbc.tex`` e
   ``main-curso.tex``, toda sigla (em caixa alta, plural ``-s`` ou forma mista
   conforme o guia §2.8 b/c) pertence ao manifesto ou às exceções justificadas,
   e sua primeira menção visível traz a forma por extenso seguida da sigla entre
   parênteses (§2.8).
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

import pytest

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

# Macros do preâmbulo do alvo SIBI cujo argumento aparece impresso na capa ou na
# folha de rosto antes dos elementos pré-textuais.
COMANDOS_PREAMBULO_VISIVEIS = (
    "ufopatitulo",
    "ufopasubtitulo",
    "ufopaautor",
    "ufopaorientador",
    "ufopacoorientador",
    "ufopainstituicao",
    "ufopaunidade",
    "ufopacurso",
    "ufopanatureza",
    "ufopalocal",
    "ufopaano",
)

# Comandos cujos argumentos não aparecem como prosa visível na leitura final
# (rótulos, referências cruzadas, citações bibliográficas, URLs e comandos de
# inclusão) ou são bilhetes editoriais suprimidos no modo limpo (\pendente).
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
    "url",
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
# ou letra + dígito como C4/A4), aceitando sufixos como @20, -256 ou /ME e
# plural opcional com `s` minúsculo (ex.: `APIs` → token canônico `API`).
PADRAO_CAIXA_ALTA = re.compile(
    r"(?<![\\A-Za-zÀ-ú0-9])"
    r"([A-ZÀ-Ú]{2,}(?:[0-9]+|@[0-9]+|-[0-9]+)*"
    r"|[A-ZÀ-Ú]@[0-9]+"
    r"|[A-ZÀ-Ú][0-9]+)"
    r"(?:s)?(?![A-Za-zÀ-ú0-9])"
)

# Siglas em forma mista (guia da UFOPA, §2.8 b/c): duas ou mais maiúsculas
# seguidas de minúsculas (ex.: `CNPq`, `DDoS`, `JSONField`), mais lista de
# vigilância para siglas pronunciáveis grafadas só com inicial maiúscula.
PADRAO_FORMA_MISTA = re.compile(
    r"(?<![\\A-Za-zÀ-ú0-9])([A-ZÀ-Ú]{2,}[a-zà-ú]+[A-Za-zÀ-ú0-9]*)(?![A-Za-zÀ-ú0-9])"
)
SIGLAS_MISTAS_VIGILANCIA: tuple[str, ...] = (
    "Bndes",
    "Capes",
    "CNPq",
    "Dataprev",
    "Detran",
    "Embrapa",
    "Enem",
    "Fapesp",
    "Ibama",
    "Inep",
    "Sefaz",
    "Serpro",
    "Ufopa",
    "UnB",
    "Unesco",
)
PADRAO_VIGILANCIA_MISTA = re.compile(
    r"(?<![\\A-Za-zÀ-ú0-9])("
    + "|".join(re.escape(s) for s in SIGLAS_MISTAS_VIGILANCIA)
    + r")(?![A-Za-zÀ-ú0-9])"
)

# Gramática única para códigos internos do projeto (R1–R8, A1–A8, RNxx, RFxx, RNFxx, UCxx).
GRAMATICA_CODIGO_PROJETO = r"(?:R|A)[1-8]|(?:RN|RF|RNF|UC)\d{2}"
PADRAO_TOKEN_CODIGO = re.compile(GRAMATICA_CODIGO_PROJETO)
PADRAO_CODIGO_PROJETO = re.compile(
    rf"(?<![\\A-Za-zÀ-ú0-9])(?<!papel sulfite )({GRAMATICA_CODIGO_PROJETO})(?![A-Za-zÀ-ú0-9])"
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
        if caminho not in textos_figuras:
            raise AssertionError(
                f"figura incluída sem fonte em scripts/gerar_figuras.PAGINAS: {caminho}"
            )
        return f"\n{textos_figuras[caminho]}\n"

    return re.sub(r"\\includegraphics\*?\s*(?:\[[^\]]*\]\s*)*\{([^}]+)\}", _trocar, texto)


def _sem_comentarios(texto: str) -> str:
    padrao = re.compile(r"(\\(?:url|href)\{[^{}]*\})|(?<!\\)%.*")
    return "\n".join(padrao.sub(lambda m: m.group(1) or "", linha) for linha in texto.splitlines())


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
    return pos if profundidade == 0 else None


def _extrair_argumentos_comandos(texto: str, comandos: tuple[str, ...]) -> str:
    """Extrai o texto dos argumentos ``{...}`` de macros do preâmbulo visíveis no PDF."""
    padrao = re.compile(r"\\(" + "|".join(comandos) + r")\b")
    trechos: list[str] = []
    pos = 0
    n = len(texto)
    while pos < n:
        m = padrao.search(texto, pos)
        if m is None:
            break
        cursor = m.end()
        while cursor < n and texto[cursor] in " \t\n":
            cursor += 1
        if cursor < n and texto[cursor] == "{":
            fim = _consumir_grupo_delimitado(texto, cursor, "{", "}")
            if fim is not None:
                trechos.append(texto[cursor + 1 : fim - 1])
                pos = fim
                continue
        pos = m.end()
    return "\n".join(trechos)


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
                raise AssertionError(
                    f"grupo opcional não fechado em \\{cmd}: {texto[m.start() : m.start() + 60]}"
                )
            cursor = fim_opc
            while cursor < n and texto[cursor] in " \t":
                cursor += 1
        if cursor < n and texto[cursor] == "{":
            fim_arg = _consumir_grupo_delimitado(texto, cursor, "{", "}")
            if fim_arg is None:
                raise AssertionError(
                    f"grupo não fechado em \\{cmd}: {texto[m.start() : m.start() + 60]}"
                )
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
                        if fim_extra is None:
                            raise AssertionError(
                                f"grupo não fechado em \\{cmd}: {texto[m.start() : m.start() + 60]}"
                            )
                        cursor = fim_extra
                        continue
                    break
        quebras = texto[m.start() : cursor].count("\n")
        saida.append("\n" * quebras + " ")
        pos = cursor
    return "".join(saida)


def _e_caminho_real(trecho: str) -> bool:
    """Distingue caminho/rota real (``TCC/papers/``, ``/itens/1``) de barra entre siglas."""
    if trecho.startswith("/") or trecho.endswith("/") or trecho.count("/") >= 2:
        return True
    # Uma barra só: é caminho se houver segmento com minúscula, underline ou extensão.
    return bool(re.search(r"[a-zà-ú_]", trecho) or re.search(r"\.[a-z0-9]+$", trecho))


def _limpar_caminhos_em_code(texto: str) -> str:
    """Dentro de ``\\code{...}``, descarta só o que for caminho de fato, preservando o resto."""
    padrao = re.compile(r"\\code\b")
    padrao_barra = re.compile(r"(?<!\S)(?:/?[A-Za-zÀ-ú0-9_.\-]+/)+[A-Za-zÀ-ú0-9_.\-]*(?!\S)")
    saida: list[str] = []
    pos = 0
    n = len(texto)
    while pos < n:
        m = padrao.search(texto, pos)
        if m is None:
            saida.append(texto[pos:])
            break
        saida.append(texto[pos : m.start()])
        cursor = m.end()
        while cursor < n and texto[cursor] in " \t":
            cursor += 1
        if cursor < n and texto[cursor] == "{":
            fim = _consumir_grupo_delimitado(texto, cursor, "{", "}")
            if fim is not None:
                interno = texto[cursor + 1 : fim - 1]
                interno_limpo = padrao_barra.sub(
                    lambda c: " " if _e_caminho_real(c.group(0)) else c.group(0),
                    interno,
                )
                saida.append(f"\\code{{{interno_limpo}}}")
                pos = fim
                continue
        saida.append(texto[m.start() : m.end()])
        pos = m.end()
    return "".join(saida)


def _limpar_para_texto_visivel(texto: str) -> str:
    """Extrai apenas o texto visível em prosa/tabelas/figuras, ignorando marcação opaca."""
    limpo = _sem_comentarios(texto)
    limpo = _injetar_texto_de_figuras(limpo)
    # Remove \hyperref[rotulo] mantendo o texto visível {conteudo}.
    limpo = re.sub(r"\\hyperref\[[^\]]*\]", " ", limpo)
    # Em \href{url}{texto}, descarta {url} e mantém {texto}.
    limpo = re.sub(r"\\href\{[^}]*\}", " ", limpo)
    limpo = _limpar_caminhos_em_code(limpo)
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
    """Lê ``arquivo`` expandindo ``\\input{...}`` e metadados visíveis do preâmbulo."""
    bruto = _sem_comentarios(arquivo.read_text(encoding="utf-8"))
    partes: list[tuple[str, str]] = []
    rel = arquivo.relative_to(RAIZ).as_posix() if arquivo.is_relative_to(RAIZ) else arquivo.name
    if inicio_documento and r"\begin{document}" in bruto:
        preambulo, corpo = bruto.split(r"\begin{document}", 1)
        visivel_preambulo = _extrair_argumentos_comandos(preambulo, COMANDOS_PREAMBULO_VISIVEIS)
        if visivel_preambulo.strip():
            partes.append((rel, visivel_preambulo))
        bruto = corpo
    base = raiz_doc or arquivo.parent
    pos = 0
    for m in re.finditer(r"\\input\{([^}]+)\}", bruto):
        trecho = bruto[pos : m.start()]
        if trecho:
            partes.append((rel, trecho))
        alvo_nome = m.group(1).strip()
        if alvo_nome not in INPUTS_IGNORADOS:
            alvo = base / (alvo_nome if alvo_nome.endswith(".tex") else f"{alvo_nome}.tex")
            if alvo.is_file():
                partes.extend(_expandir_inputs(alvo, inicio_documento=False, raiz_doc=base))
        pos = m.end()
    restante = bruto[pos:]
    if restante:
        partes.append((rel, restante))
    return partes


def _extrair_resumos_artigo(arquivo: Path) -> str:
    """Extrai o texto dos blocos de resumo próprios dos alvos em formato de artigo."""
    bruto = _sem_comentarios(arquivo.read_text(encoding="utf-8"))
    trechos: list[str] = []
    for ambiente in ("resumo", "abstract"):
        padrao_amb = rf"\\begin\{{{ambiente}\}}(.*?)\\end\{{{ambiente}\}}"
        for m in re.finditer(padrao_amb, bruto, re.DOTALL):
            trechos.append(m.group(1))
    for m in re.finditer(r"\\cursoresumo\b", bruto):
        cursor = m.end()
        for _ in range(2):
            while cursor < len(bruto) and bruto[cursor] in " \t\n":
                cursor += 1
            if cursor < len(bruto) and bruto[cursor] == "{":
                fim = _consumir_grupo_delimitado(bruto, cursor, "{", "}")
                if fim is not None:
                    trechos.append(bruto[cursor + 1 : fim - 1])
                    cursor = fim
    return "\n".join(trechos)


def _extrair_ocorrencias_siglas(texto_visivel: str) -> list[tuple[str, int]]:
    """Devolve ``(token_canonico, offset)`` para caixa alta, plurais ``-s`` e forma mista."""
    achados: list[tuple[str, int]] = []
    spans_caixa_alta: list[tuple[int, int]] = []

    for m in PADRAO_CAIXA_ALTA.finditer(texto_visivel):
        achados.append((m.group(1), m.start()))
        spans_caixa_alta.append((m.start(), m.end()))

    for m in PADRAO_FORMA_MISTA.finditer(texto_visivel):
        if any(a <= m.start() and m.end() <= b for a, b in spans_caixa_alta):
            continue
        achados.append((m.group(1), m.start()))

    spans_cobertos = spans_caixa_alta + [(pos, pos + len(tok)) for tok, pos in achados]
    for m in PADRAO_VIGILANCIA_MISTA.finditer(texto_visivel):
        if any(a <= m.start() and m.end() <= b for a, b in spans_cobertos):
            continue
        achados.append((m.group(1), m.start()))

    achados.sort(key=lambda item: item[1])
    return achados


def _normalizar_espacos_e_comandos(texto: str) -> str:
    """Remove formatação LaTeX leve e normaliza espaços preservando a caixa."""
    t = re.sub(r"\\(?:textit|emph|textbf)\{([^}]*)\}", r"\1", texto)
    t = t.replace("~", " ").replace(r"\,", " ")
    return re.sub(r"\s+", " ", t).strip()


def _e_codigo_de_projeto(token: str, contexto_antes: str) -> bool:
    return bool(
        PADRAO_TOKEN_CODIGO.fullmatch(token)
        and not (token == "A4" and contexto_antes.rstrip().endswith("papel sulfite"))
    )


def _primeira_mencao_expandida(texto_visivel: str, sigla: str, extenso: str) -> tuple[bool, str]:
    """Confere se a primeira menção visível de ``sigla`` vem precedida de ``extenso (SIGLA)``."""
    normalizado = _normalizar_espacos_e_comandos(texto_visivel)
    extenso_norm = _normalizar_espacos_e_comandos(extenso).casefold()
    padrao_token = re.compile(rf"(?<![\\A-Za-zÀ-ú0-9]){re.escape(sigla)}(?:s)?(?![A-Za-zÀ-ú0-9])")
    m = padrao_token.search(normalizado)
    if m is None:
        return False, "sigla não encontrada no texto"

    # Exige que a primeira menção esteja entre parênteses; o numeral romano
    # (`I` ou `II`) é restrito a `TCC` e, se aparecer ao fim do extenso, tem de
    # coincidir com o numeral dentro dos parênteses (ex.: `Curso I (TCC I)`).
    inicio_token = m.start()
    fim_token = m.end()
    depois = normalizado[fim_token:]
    if sigla == "TCC":
        m_sufixo = re.match(r"^(?:\s+(II|I))?\)", depois)
        if m_sufixo is None:
            trecho = normalizado[max(0, inicio_token - 45) : min(len(normalizado), fim_token + 25)]
            return False, f"primeira menção não está entre parênteses: ...{trecho}..."
        numeral_sigla = m_sufixo.group(1)
    else:
        if not depois.startswith(")"):
            trecho = normalizado[max(0, inicio_token - 45) : min(len(normalizado), fim_token + 25)]
            return False, f"primeira menção não está entre parênteses: ...{trecho}..."
        numeral_sigla = None

    antes = normalizado[:inicio_token]
    if not antes.endswith("("):
        trecho = normalizado[max(0, inicio_token - 45) : min(len(normalizado), fim_token + 25)]
        return False, f"primeira menção não abre parênteses antes da sigla: ...{trecho}..."

    antes_paren = antes[:-1].rstrip()
    if sigla == "TCC":
        m_num_ext = re.search(r"\s+(II|I)$", antes_paren)
        if m_num_ext is not None:
            numeral_extenso = m_num_ext.group(1)
            antes_paren = antes_paren[: m_num_ext.start()].rstrip()
            if numeral_sigla != numeral_extenso:
                trecho = normalizado[
                    max(0, inicio_token - 65) : min(len(normalizado), fim_token + 25)
                ]
                return False, (
                    f"numeral após o extenso ('{numeral_extenso}') diverge do numeral na "
                    f"sigla ('{numeral_sigla or 'nenhum'}'): ...{trecho}..."
                )

    if not antes_paren.casefold().endswith(extenso_norm):
        trecho = normalizado[max(0, inicio_token - 65) : min(len(normalizado), fim_token + 25)]
        return False, (
            f"primeira menção não traz '{extenso}' imediatamente antes de '({sigla})': "
            f"...{trecho}..."
        )
    return True, ""


def _extrair_espec_tabularx(tex: str) -> str | None:
    """Extrai o argumento de colunas de ``tabularx`` mesmo com chaves aninhadas."""
    m = re.search(r"\\begin\{tabularx\}", tex)
    if m is None:
        return None
    cursor = m.end()
    for _ in range(2):
        while cursor < len(tex) and tex[cursor] in " \t\n":
            cursor += 1
        fim = _consumir_grupo_delimitado(tex, cursor, "{", "}")
        if fim is None:
            return None
        largura_ou_espec = tex[cursor + 1 : fim - 1]
        cursor = fim
    return largura_ou_espec


def _remover_decoradores_coluna(espec: str) -> str:
    """Remove blocos ``@{...}``, ``>{...}`` e ``<{...}`` preservando descritores de coluna."""
    saida: list[str] = []
    pos = 0
    while pos < len(espec):
        if espec[pos] in "@><" and pos + 1 < len(espec) and espec[pos + 1] == "{":
            fim = _consumir_grupo_delimitado(espec, pos + 1, "{", "}")
            if fim is not None:
                pos = fim
                continue
        saida.append(espec[pos])
        pos += 1
    return "".join(saida)


def _validar_lista_sem_pagina(tex: str) -> list[str]:
    """Confere que a tabela gerada tem 2 colunas e não inclui números de página."""
    erros: list[str] = []
    espec_bruta = _extrair_espec_tabularx(tex)
    if espec_bruta is None:
        return ["ambiente tabularx ausente na lista gerada"]
    espec = _remover_decoradores_coluna(espec_bruta)
    colunas = re.findall(r"[lrcXp]", espec)
    if len(colunas) != 2:
        erros.append(f"esperadas 2 colunas (sigla e extenso), encontradas {len(colunas)}: {espec}")

    for num, linha in enumerate(tex.splitlines(), 1):
        limpa = linha.strip()
        if not limpa or limpa.startswith(("%", r"\begin", r"\end")):
            continue
        if limpa.count("&") != 1:
            erros.append(f"linha {num} deve ter exatamente 1 '&': {limpa}")
        if re.search(r"\\pageref\b|\\dotfill\b|\\hfill\b", limpa):
            erros.append(f"linha {num} contém marcação de página: {limpa}")
        if re.search(r"(?:&|,|\bp\.)\s*\d+\s*(?:\\\\)?$", limpa):
            erros.append(f"linha {num} termina com número de página: {limpa}")
    return erros


def _validar_bloco_lista_siglas(bloco: str, titulo: str) -> None:
    """Guia (PDF p. 37, §2.5.1 e §2.6): título, sem número de página e sem alterar espaçamento."""
    assert titulo in bloco
    assert r"\thispagestyle{empty}" in bloco
    proibido = re.search(
        r"singlespace"
        r"|\\(?:singlespacing|setstretch|linespread|doublespacing|baselinestretch|fontsize)(?![A-Za-z])"
        r"|\\begin\{(?:spacing|doublespace)\}"
        r"|\\(?:setlength|addtolength|advance)\s*\{?\s*\\baselineskip"
        r"|\\baselineskip\s*=?\s*-?[\d.]",
        bloco,
    )
    assert proibido is None, (
        f"a lista de siglas usa o espaçamento 1,5 global (guia, PDF p. 37), sem {proibido.group(0)}"
    )
    assert r"\input{siglas-lista}" in bloco
    assert r"\clearpage" in bloco


def _validar_ordem_pretextual_sibi(sibi_sem_comentarios: str) -> None:
    """Guia (§3.2) e NBR 14724: listas de figuras/tabelas (se houver) precedem a de siglas."""
    assert r"\ufopalistasiglas" in sibi_sem_comentarios, (
        "texto/tcc1/main.tex deve incluir \\ufopalistasiglas"
    )
    pos_abs = sibi_sem_comentarios.index(r"\ufopaabstract")
    pos_sig = sibi_sem_comentarios.index(r"\ufopalistasiglas")
    pos_sum = sibi_sem_comentarios.index(r"\ufopasumario")
    assert pos_abs < pos_sig < pos_sum, (
        "\\ufopalistasiglas deve vir depois de \\ufopaabstract e antes de \\ufopasumario"
    )
    for cmd in (r"\listoffigures", r"\listoftables"):
        if cmd in sibi_sem_comentarios:
            assert sibi_sem_comentarios.index(cmd) < pos_sig, (
                f"{cmd} deve preceder \\ufopalistasiglas (NBR 14724)"
            )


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
    # A tabela que continua na página seguinte recebe o rótulo como segundo argumento.
    for m in re.finditer(
        r"\\begin\{tabelacontinua\}\s*\{[^{}]*\}\s*\{([^{}]+)\}", texto_com_refs
    ):
        pos_definicao.setdefault(m.group(1), m.start())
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
    assert siglas.TITULO_LISTA == "LISTA DE SIGLAS"


def test_toda_sigla_do_manifesto_aparece_no_texto():
    """Guia da UFOPA (§3.2.9.3): a lista contém apenas siglas utilizadas no texto."""
    siglas = _carregar_siglas()
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)
    texto_visivel = "\n".join(_limpar_para_texto_visivel(t) for _, t in partes)
    ausentes = [
        s.sigla
        for s in siglas.TODAS
        if not re.search(
            rf"(?<![\\A-Za-zÀ-ú0-9]){re.escape(s.sigla)}(?:s)?(?![A-Za-zÀ-ú0-9])",
            texto_visivel,
        )
    ]
    assert ausentes == [], (
        f"siglas no manifesto que não aparecem no texto: {ausentes}. "
        "Remova do manifesto ou confira o texto."
    )


def test_toda_excecao_ocorre_no_texto_visivel():
    """Toda exceção declarada precisa ocorrer de fato nas capturas do extrator."""
    siglas = _carregar_siglas()
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)
    for alvo_artigo in (MAIN_SBC, MAIN_CURSO):
        resumo = _extrair_resumos_artigo(alvo_artigo)
        if resumo.strip():
            partes.append((alvo_artigo.relative_to(RAIZ).as_posix(), resumo))

    capturados: set[str] = set()
    for _, trecho in partes:
        visivel = _limpar_para_texto_visivel(trecho)
        for token, _ in _extrair_ocorrencias_siglas(visivel):
            capturados.add(token)

    mortas = [e.termo for e in siglas.EXCECOES if e.termo not in capturados]
    assert mortas == [], (
        f"exceções que nunca ocorrem nas capturas do texto visível: {mortas}. "
        "Remova as exceções mortas ou fantasmas de scripts/siglas.py."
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
    erros_pagina = _validar_lista_sem_pagina(tex)
    assert erros_pagina == [], "\n".join(erros_pagina)


def test_ufopa_sty_define_lista_de_siglas_conforme_guia():
    """Título centralizado sem número (§2.5.1), sem número de página (§2.6) e em espaço 1,5."""
    siglas = _carregar_siglas()
    conteudo = UFOPA_STY.read_text(encoding="utf-8")
    assert r"\newcommand{\ufopalistasiglas}" in conteudo
    bloco = conteudo.split(r"\newcommand{\ufopalistasiglas}", 1)[1].split(r"\newcommand", 1)[0]
    _validar_bloco_lista_siglas(bloco, siglas.TITULO_LISTA)


def test_posicionamento_nos_tres_alvos():
    """Guia (§3.2 e §3.3): ordem pré-textual no SIBI e ausência nos artigos."""
    sibi = _sem_comentarios(MAIN_SIBI.read_text(encoding="utf-8"))
    _validar_ordem_pretextual_sibi(sibi)

    sbc = _sem_comentarios(MAIN_SBC.read_text(encoding="utf-8"))
    curso = _sem_comentarios(MAIN_CURSO.read_text(encoding="utf-8"))
    assert r"\ufopalistasiglas" not in sbc, "alvo SBC é artigo (§3.3) e não leva lista de siglas"
    assert r"\ufopalistasiglas" not in curso, (
        "alvo do curso é artigo (§3.3) e não leva lista de siglas"
    )


# --- Conformidade no texto em ordem de leitura --------------------------------


def test_toda_sigla_em_caixa_alta_esta_no_manifesto_ou_excecoes():
    """Nenhuma sigla (caixa alta, plural ou forma mista) surge sem declaração ou exceção."""
    siglas = _carregar_siglas()
    conhecidas = {s.sigla for s in siglas.TODAS}
    excecoes = {e.termo for e in siglas.EXCECOES}
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)
    for alvo_artigo in (MAIN_SBC, MAIN_CURSO):
        resumo = _extrair_resumos_artigo(alvo_artigo)
        if resumo.strip():
            partes.append((alvo_artigo.relative_to(RAIZ).as_posix(), resumo))

    desconhecidas: list[str] = []
    for arquivo, trecho in partes:
        visivel = _limpar_para_texto_visivel(trecho)
        for token, offset in _extrair_ocorrencias_siglas(visivel):
            contexto = visivel[max(0, offset - 25) : offset]
            if _e_codigo_de_projeto(token, contexto):
                continue
            if token not in conhecidas and token not in excecoes:
                linha = visivel[:offset].count("\n") + 1
                desconhecidas.append(f"{arquivo}:{linha}: {token}")

    assert desconhecidas == [], "siglas fora do manifesto e das exceções:\n  " + "\n  ".join(
        desconhecidas
    )


def test_primeira_mencao_visivel_traz_forma_por_extenso():
    """Guia (§2.8): na primeira menção visível (inclusive resumos dos artigos), vem expandida."""
    siglas = _carregar_siglas()
    partes = _expandir_inputs(MAIN_SIBI, inicio_documento=True)
    texto_sibi = "\n".join(_limpar_para_texto_visivel(t) for _, t in partes)

    violacoes: list[str] = []
    for entry in siglas.TODAS:
        ok, motivo = _primeira_mencao_expandida(texto_sibi, entry.sigla, entry.extenso)
        if not ok:
            violacoes.append(f"{MAIN_SIBI.name}:{entry.sigla}: {motivo}")

    for alvo_artigo in (MAIN_SBC, MAIN_CURSO):
        resumo_limpo = _limpar_para_texto_visivel(_extrair_resumos_artigo(alvo_artigo))
        if not resumo_limpo.strip():
            continue
        texto_alvo = f"{resumo_limpo}\n{texto_sibi}"
        for entry in siglas.TODAS:
            if not re.search(
                rf"(?<![\\A-Za-zÀ-ú0-9]){re.escape(entry.sigla)}(?:s)?(?![A-Za-zÀ-ú0-9])",
                resumo_limpo,
            ):
                continue
            ok, motivo = _primeira_mencao_expandida(texto_alvo, entry.sigla, entry.extenso)
            if not ok:
                violacoes.append(f"{alvo_artigo.name}:{entry.sigla}: {motivo}")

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
        r"\code{GET /api/v1/itens} e \code{TCC/papers/} e \code{API/PNCP}."
        "\n"
        r"\begin{tabularx}{\textwidth}{@{}lXXl@{}} item & \end{tabularx}"
        "\n"
        r"O Portal Nacional de Contratações Públicas (PNCP) publica dados."
    )
    visivel = _limpar_para_texto_visivel(amostra)
    achados = [tok for tok, _ in _extrair_ocorrencias_siglas(visivel)]
    assert achados == ["GET", "API", "PNCP", "PNCP"]


def test_contraprova_url_com_porcento_e_grupo_nao_fechado():
    mutante = (
        r"Disponível em \url{https://exemplo.br/Lei%20de%20Licitacoes}. "
        "A ZZZQ e a CPU aparecem aqui."
    )
    visivel = _limpar_para_texto_visivel(mutante)
    achados = [tok for tok, _ in _extrair_ocorrencias_siglas(visivel)]
    assert achados == ["ZZZQ", "CPU"]

    mutante_href = (
        r"Consultar \href{https://exemplo.br/Lei%20de%20Licitacoes}{texto}. "
        "A ZZZQ e a CPU aparecem aqui."
    )
    visivel_href = _limpar_para_texto_visivel(mutante_href)
    achados_href = [tok for tok, _ in _extrair_ocorrencias_siglas(visivel_href)]
    assert achados_href == ["ZZZQ", "CPU"]

    with pytest.raises(AssertionError, match="grupo"):
        _remover_comandos(r"\url{https://exemplo.br/sem-fechar", ("url",))

    with pytest.raises(AssertionError, match="grupo"):
        _remover_comandos(r"\includegraphics[width=\textwidth{fig}", ("includegraphics",))


def test_contraprova_figura_fora_de_paginas_falha():
    for chamada in (
        r"\includegraphics{figuras/desconhecida.pdf}",
        r"\includegraphics {figuras/desconhecida.pdf}",
        r"\includegraphics [width=\textwidth]" "\n" r"{figuras/desconhecida.pdf}",
        r"\includegraphics*[width=\textwidth][page=1]{figuras/desconhecida.pdf}",
    ):
        with pytest.raises(AssertionError, match="gerar_figuras\\.PAGINAS"):
            _injetar_texto_de_figuras(chamada)

    injetado = _injetar_texto_de_figuras(
        r"\includegraphics*[width=\textwidth][page=1]" "\n" r"{figuras/casos-de-uso.pdf}"
    )
    assert "PNCP" in injetado


def test_contraprova_extrator_pega_plural_forma_mista_e_preambulo(tmp_path: Path):
    amostra = "As APIs públicas da Ufopa, financiadas pela Capes, adotam o padrão CNPq."
    achados = [tok for tok, _ in _extrair_ocorrencias_siglas(amostra)]
    assert achados == ["API", "Ufopa", "Capes", "CNPq"]

    doc = tmp_path / "main.tex"
    doc.write_text(
        r"\documentclass{article}"
        "\n"
        r"\ufopanatureza{Projeto com XYZ.}"
        "\n"
        r"\begin{document}"
        "\n"
        "Corpo.\n"
        r"\end{document}",
        encoding="utf-8",
    )
    partes = _expandir_inputs(doc, inicio_documento=True)
    assert any("XYZ" in t for _, t in partes)

    artigo = tmp_path / "artigo.tex"
    artigo.write_text(
        r"\begin{resumo}Resumo com ABC.\end{resumo}"
        "\n"
        r"\cursoresumo{Outro resumo com DEF.}{chave}",
        encoding="utf-8",
    )
    resumo = _extrair_resumos_artigo(artigo)
    assert "ABC" in resumo and "DEF" in resumo


def test_contraprova_primeira_mencao_rejeita_sigla_solta_e_tcc_ii_restrito():
    ok, _ = _primeira_mencao_expandida(
        "Consultada a interface de programação de aplicações (API) do portal. A API responde.",
        "API",
        "Interface de programação de aplicações",
    )
    assert ok

    ok_tcc, _ = _primeira_mencao_expandida(
        "Disciplina Trabalho de Conclusão de Curso (TCC II).",
        "TCC",
        "Trabalho de Conclusão de Curso",
    )
    assert ok_tcc

    ok_tcc_i, _ = _primeira_mencao_expandida(
        "Qualificação do projeto — Trabalho de Conclusão de Curso I (TCC I).",
        "TCC",
        "Trabalho de Conclusão de Curso",
    )
    assert ok_tcc_i

    ok_tcc_ii, _ = _primeira_mencao_expandida(
        "Redação final e defesa — Trabalho de Conclusão de Curso II (TCC II).",
        "TCC",
        "Trabalho de Conclusão de Curso",
    )
    assert ok_tcc_ii

    falhou_tcc_divergente, _ = _primeira_mencao_expandida(
        "Trabalho de Conclusão de Curso I (TCC II).",
        "TCC",
        "Trabalho de Conclusão de Curso",
    )
    assert not falhou_tcc_divergente

    falhou_tcc_sem_numeral, _ = _primeira_mencao_expandida(
        "Trabalho de Conclusão de Curso I (TCC).",
        "TCC",
        "Trabalho de Conclusão de Curso",
    )
    assert not falhou_tcc_sem_numeral

    falhou_api_ii, _ = _primeira_mencao_expandida(
        "Usa interface de programação de aplicações (API II).",
        "API",
        "Interface de programação de aplicações",
    )
    assert not falhou_api_ii

    falhou_ordem, _ = _primeira_mencao_expandida(
        "A API responde primeiro. Depois interface de programação de aplicações (API).",
        "API",
        "Interface de programação de aplicações",
    )
    assert not falhou_ordem


def test_contraprova_lista_sem_pagina_e_ordem_nbr_14724():
    lista_com_pagina = (
        r"\begin{tabularx}{\textwidth}{@{}llr@{}}"
        "\n"
        r"API & Interface de programação de aplicações & 12 \\"
        "\n"
        r"\end{tabularx}"
    )
    assert _validar_lista_sem_pagina(lista_com_pagina)

    lista_pageref = (
        r"\begin{tabularx}{\textwidth}{@{}lX@{}}"
        "\n"
        r"API & Interface (\pageref{sec:a}) \\"
        "\n"
        r"\end{tabularx}"
    )
    assert _validar_lista_sem_pagina(lista_pageref)

    sibi_invertido = r"\ufopaabstract \ufopalistasiglas \listoffigures \ufopasumario"
    try:
        _validar_ordem_pretextual_sibi(sibi_invertido)
    except AssertionError:
        pass
    else:
        raise AssertionError("ordem invertida de \\listoffigures após \\ufopalistasiglas passou")


def test_contraprova_espacamento_bloco_lista_siglas():
    siglas = _carregar_siglas()
    bloco_valido = (
        r"\thispagestyle{empty}"
        f"\n{siglas.TITULO_LISTA}\n"
        r"\par\vspace{\baselineskip}"
        "\n"
        r"\input{siglas-lista}"
        "\n"
        r"\clearpage"
    )
    _validar_bloco_lista_siglas(bloco_valido, siglas.TITULO_LISTA)

    for instrucao in (
        r"\begin{singlespace}",
        r"\setstretch{1.0}",
        r"\linespread{1.0}",
        r"\doublespacing",
        r"\renewcommand{\baselinestretch}{1.0}",
        r"\linespread1\selectfont",
        r"\setstretch1",
        r"\begin{spacing}{1.0}",
        r"\begin{doublespace}",
        r"\setlength{\baselineskip}{12pt}",
        r"\setlength {\baselineskip}{12pt}",
        r"\addtolength{\baselineskip}{-3pt}",
        r"\baselineskip=12pt",
        r"\baselineskip 12pt",
        r"\advance\baselineskip by -3pt",
        r"\fontsize{12}{12}\selectfont",
    ):
        with pytest.raises(AssertionError):
            _validar_bloco_lista_siglas(f"{bloco_valido}\n{instrucao}", siglas.TITULO_LISTA)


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


def test_contraprova_tabela_que_continua_define_os_codigos():
    """O rótulo da ``tabelacontinua`` é o segundo argumento, sem ``\\label`` no fonte."""
    tabela = (
        "\\begin{tabelacontinua}\n"
        "  {Requisitos essenciais, por módulo}\n"
        "  {tab:rf-essenciais}\n"
        "  {Elaborado pelo autor.}{lp}{Código & Requisito}\n"
        "  RF01 & Conduzir a elaboração\n"
        "\\end{tabelacontinua}"
    )
    assert _verificar_codigos_antes_da_definicao(tabela) == []
    assert _verificar_codigos_antes_da_definicao("O RF01 conduz a elaboração.\n" + tabela)
