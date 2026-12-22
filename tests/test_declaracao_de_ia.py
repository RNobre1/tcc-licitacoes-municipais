"""Guarda da declaração de uso de inteligência artificial no texto.

Decidido em 21/12/2026 (`TCC/decisões/2026-12-21-declaracao-de-uso-de-ia.md`):
o texto declara o uso de IA numa subseção da metodologia, como pede o art. 28
da Resolução CNE/CP nº 1/2026. A declaração precisa nomear as ferramentas e
cobrir as quatro finalidades que o artigo lista.

Três falhas seriam silenciosas sem esta guarda:

- a declaração escrita só dentro de `\\pendente{}`, que some na versão de
  entrega, de modo que a orientação receberia o PDF sem ela;
- a citação da Resolução apontando para uma entrada marcada `VERIFICAR`, que o
  projeto proíbe citar;
- a sigla IA aparecendo, em alguma seção anterior, antes da forma por extenso.
"""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TEXTO = RAIZ / "texto" / "tcc1"
METODOLOGIA = TEXTO / "secoes" / "03-metodologia.tex"
REFS = RAIZ / "texto" / "comum" / "refs.bib"

CHAVE_RESOLUCAO = "brasil2026resolucaocnecp1"

FERRAMENTAS = ("Claude", "Gemini", "GPT", "Consensus")
FINALIDADES_DO_ART_28 = ("texto", "análise de dados", "revisão bibliográfica", "programação")


def _sem_comentarios(tex: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", tex)


def _sem_pendentes(tex: str) -> str:
    """Remove `\\pendente{...}` com chaves aninhadas, como faz a versão de entrega."""
    saida = []
    i = 0
    marcador = "\\pendente{"
    while i < len(tex):
        if tex.startswith(marcador, i):
            profundidade = 1
            j = i + len(marcador)
            while j < len(tex) and profundidade:
                if tex[j] == "{":
                    profundidade += 1
                elif tex[j] == "}":
                    profundidade -= 1
                j += 1
            i = j
            continue
        saida.append(tex[i])
        i += 1
    return "".join(saida)


def _corpo_da_subsecao() -> str:
    tex = _sem_comentarios(METODOLOGIA.read_text(encoding="utf-8"))
    inicio = re.search(r"\\subsection\{Uso de inteligência artificial\}", tex)
    assert inicio, "falta a subseção 'Uso de inteligência artificial' na metodologia"
    resto = tex[inicio.end() :]
    fim = re.search(r"\\(sub)?section\{", resto)
    return resto[: fim.start()] if fim else resto


def _visivel(tex: str) -> str:
    return re.sub(r"\s+", " ", _sem_pendentes(tex))


def test_subsecao_existe_com_rotulo():
    corpo = _corpo_da_subsecao()
    assert "\\label{subsec:uso-de-ia}" in corpo


def test_declaracao_nomeia_ferramentas_fora_de_pendente():
    visivel = _visivel(_corpo_da_subsecao())
    faltando = [f for f in FERRAMENTAS if f not in visivel]
    assert not faltando, f"ferramentas ausentes do texto de entrega: {faltando}"


def test_declaracao_cobre_as_quatro_finalidades_do_art_28():
    visivel = _visivel(_corpo_da_subsecao()).lower()
    faltando = [f for f in FINALIDADES_DO_ART_28 if f not in visivel]
    assert not faltando, f"finalidades do art. 28 ausentes: {faltando}"


def test_declaracao_afirma_responsabilidade_do_autor():
    visivel = _visivel(_corpo_da_subsecao()).lower()
    assert "responde" in visivel and "autor" in visivel


def test_declaracao_cita_a_resolucao_verificada():
    visivel = _visivel(_corpo_da_subsecao())
    assert re.search(r"\\(?:text|paren)?cite\{[^}]*" + CHAVE_RESOLUCAO, visivel)
    refs = REFS.read_text(encoding="utf-8")
    entrada = re.search(r"@\w+\{" + CHAVE_RESOLUCAO + r",(.*?)\n\}", refs, re.S)
    assert entrada, f"falta a entrada {CHAVE_RESOLUCAO} em refs.bib"
    bloco_antes = refs[max(0, entrada.start() - 600) : entrada.start()]
    assert "VERIFICAR" not in entrada.group(1)
    assert "VERIFICAR" not in bloco_antes.split("\n\n")[-1]


def test_sigla_ia_vem_por_extenso_na_primeira_mencao():
    main = (TEXTO / "main.tex").read_text(encoding="utf-8")
    secoes = re.findall(r"\\input\{(secoes/[^}]+)\}", main)
    texto = " ".join(
        _visivel(_sem_comentarios((TEXTO / f"{s}.tex").read_text(encoding="utf-8"))) for s in secoes
    )
    primeira = re.search(r"\bIA\b", texto)
    assert primeira, "a sigla IA não aparece no texto"
    antes = texto[max(0, primeira.start() - 40) : primeira.end() + 1]
    assert re.search(r"inteligência artificial \(IA\)", antes, re.I), (
        f"primeira menção de IA sem a forma por extenso: ...{antes}..."
    )


def test_readme_aponta_para_a_declaracao_no_texto() -> None:
    """Quem chega pelo repositório encontra onde a declaração está.

    O README não repete a declaração, só aponta para ela: o arquivo e o nome
    da subseção têm de bater com o texto, para o ponteiro não envelhecer
    quando a subseção mudar de lugar.
    """
    readme = (RAIZ / "README.md").read_text(encoding="utf-8")
    secao = re.search(r"^## Uso de inteligência artificial\n(.*?)(?=^## |\Z)", readme, re.S | re.M)
    assert secao, "README.md sem a seção '## Uso de inteligência artificial'"
    corpo = " ".join(secao.group(1).split())
    assert METODOLOGIA.relative_to(RAIZ).as_posix() in corpo
    titulo = re.search(
        r"\\subsection\{([^}]*)\}\s*\\label\{subsec:uso-de-ia\}",
        METODOLOGIA.read_text(encoding="utf-8"),
    )
    assert titulo, "subseção de uso de IA sem título reconhecível"
    assert f"\u201c{titulo.group(1)}\u201d" in corpo or f'"{titulo.group(1)}"' in corpo
