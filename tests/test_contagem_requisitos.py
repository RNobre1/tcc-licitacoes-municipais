"""Guarda das contagens e das tabelas de requisitos citadas no texto do TCC.

POR QUE ESTA GUARDA EXISTE

O texto do TCC I diz quantas regras de negócio e quantos requisitos a
especificação tem, e tabula os requisitos essenciais. Os dois fatos vivem em
``docs/requisitos/README.md``, que é a fonte única. Em 15/12/2026 o texto dizia
trinta e nove requisitos funcionais, vinte e quatro deles essenciais, e oito não
funcionais essenciais; a especificação tinha quarenta e três, trinta e quatro e
nove, e a tabela do texto listava vinte e nove. Cada requisito novo entrou na
especificação e ninguém foi avisado de que o texto também falava dele.

O que se verifica:

1. **As contagens do texto são derivadas.** ``scripts/gerar_contagem_requisitos.py``
   lê a especificação e escreve ``texto/comum/requisitos-contagem.tex``, com os
   números por extenso. O arquivo em disco precisa ser idêntico ao gerado.
2. **Nenhum texto escreve a contagem à mão.** A varredura é regra: qualquer
   número seguido de "regras de negócio" ou de "requisitos funcionais", em
   qualquer ``.tex`` de ``texto/``, falha. O capítulo que nascer amanhã já está
   coberto.
3. **As tabelas de essenciais têm exatamente os códigos essenciais.** O
   enunciado de cada linha é uma paráfrase curta, e isso é legítimo; o conjunto
   de códigos, não.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts import gerar_contagem_requisitos as gc

RAIZ = Path(__file__).resolve().parent.parent
TEXTO = RAIZ / "texto"
GERADO = RAIZ / "texto" / "comum" / "requisitos-contagem.tex"
DESENVOLVIMENTO = RAIZ / "texto" / "tcc1" / "secoes" / "04-desenvolvimento.tex"


AMOSTRA = """# Especificação

## 4. Regras de negócio

| Código | Regra |
|---|---|
| RN01 | Uma regra |
| RN02 | Outra regra |

## 5. Requisitos funcionais

| Nível | Significado |
|---|---|
| Essencial | Sem ele o sistema não cumpre seu propósito |

| Código | Requisito | Prioridade |
|---|---|---|
| RF01 | O sistema deve fazer uma coisa | Essencial |
| RF02 | O usuário pode fazer outra | Importante |
| RF03 | O sistema deve fazer a terceira | Essencial |

## 6. Requisitos não funcionais

| Código | Requisito | Categoria | Prioridade |
|---|---|---|---|
| RNF01 | Restrição de projeto | Projeto | Essencial |
| RNF02 | Desempenho | Desempenho | Desejável |

## 9. Rastreabilidade

| Requisito | Regra | Evidência |
|---|---|---|
| RF01 | RN01 | Uma evidência de campo |
| RN02 | — | Linha que não é regra nova |
"""


# --- Números por extenso -------------------------------------------------------


@pytest.mark.parametrize(
    ("numero", "feminino", "esperado"),
    [
        (1, False, "um"),
        (1, True, "uma"),
        (2, True, "duas"),
        (9, False, "nove"),
        (11, False, "onze"),
        (14, False, "quatorze"),
        (20, False, "vinte"),
        (22, True, "vinte e duas"),
        (34, False, "trinta e quatro"),
        (43, False, "quarenta e três"),
        (91, True, "noventa e uma"),
    ],
)
def test_por_extenso(numero: int, feminino: bool, esperado: str):
    assert gc.por_extenso(numero, feminino=feminino) == esperado


@pytest.mark.parametrize("numero", [0, 100, -1])
def test_por_extenso_recusa_fora_da_faixa(numero: int):
    with pytest.raises(ValueError, match="fora da faixa"):
        gc.por_extenso(numero, feminino=False)


# --- Leitura da especificação --------------------------------------------------


def test_le_regras_e_requisitos_com_a_prioridade():
    lidos = gc.requisitos(AMOSTRA)
    assert lidos == {
        "RN01": None,
        "RN02": None,
        "RF01": "Essencial",
        "RF02": "Importante",
        "RF03": "Essencial",
        "RNF01": "Essencial",
        "RNF02": "Desejável",
    }


def test_codigo_repetido_e_recusado():
    repetida = AMOSTRA.replace("| RF03 |", "| RF01 |")
    with pytest.raises(ValueError, match="RF01"):
        gc.requisitos(repetida)


def test_contagem_da_amostra():
    assert gc.contagem(AMOSTRA) == {
        "regras": 2,
        "funcionais": 3,
        "nao_funcionais": 2,
        "funcionais_essenciais": 2,
        "nao_funcionais_essenciais": 1,
    }


def test_o_arquivo_gerado_define_as_contagens_por_extenso():
    tex = gc.gerar_tex(AMOSTRA)
    assert r"\newcommand{\TotalRegrasDeNegocio}{duas}" in tex
    assert r"\newcommand{\TotalRequisitosFuncionais}{três}" in tex
    assert r"\newcommand{\TotalRequisitosNaoFuncionais}{dois}" in tex
    assert r"\newcommand{\EssenciaisFuncionais}{dois}" in tex
    assert r"\newcommand{\EssenciaisNaoFuncionais}{um}" in tex


# --- Frescor: disco == gerado --------------------------------------------------


def test_o_arquivo_de_contagem_esta_atualizado():
    assert GERADO.is_file(), (
        f"{GERADO.relative_to(RAIZ)} não existe. "
        "Rode `python scripts/gerar_contagem_requisitos.py`."
    )
    assert GERADO.read_text(encoding="utf-8") == gc.gerar_tex(gc.ler_fonte()), (
        f"{GERADO.relative_to(RAIZ)} divergiu da especificação. Não edite o arquivo "
        "gerado: rode `python scripts/gerar_contagem_requisitos.py`."
    )


# --- Varredura: nenhuma contagem escrita à mão --------------------------------


def _sem_comentarios(texto: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*", "", linha) for linha in texto.splitlines())


def _fontes_do_texto() -> list[Path]:
    return [
        p
        for p in sorted(TEXTO.rglob("*.tex"))
        if not any(parte.startswith("limpo-") for parte in p.parts) and p != GERADO
    ]


def _contagem_a_mao() -> re.Pattern[str]:
    """Número, por extenso ou em algarismos, seguido do que a especificação conta.

    As palavras saem do próprio ``por_extenso``: a lista de números não é
    mantida em dois lugares.
    """
    palavras = {gc.por_extenso(n, feminino=f) for n in range(1, 100) for f in (False, True)}
    numero = "|".join(
        re.escape(p).replace(r"\ ", r"\s+") for p in sorted(palavras, key=len, reverse=True)
    )
    objeto = r"(?:regras\s+de\s+negócio|requisitos\s+(?:não\s+)?funcionais|(?:não\s+)?funcionais)"
    return re.compile(rf"\b(?:{numero}|\d+)\s+{objeto}\b", re.IGNORECASE)


def test_a_varredura_pega_a_contagem_escrita_a_mao():
    padrao = _contagem_a_mao()
    assert padrao.search("reúne vinte e duas regras de negócio")
    assert padrao.search("trinta e\n nove requisitos funcionais")
    assert padrao.search("vinte e quatro funcionais e oito não funcionais")
    assert padrao.search("43 requisitos funcionais")
    assert not padrao.search(r"reúne \TotalRegrasDeNegocio{} regras de negócio")


def test_nenhum_texto_escreve_a_contagem_a_mao():
    padrao = _contagem_a_mao()
    achados = []
    for fonte in _fontes_do_texto():
        for m in padrao.finditer(_sem_comentarios(fonte.read_text(encoding="utf-8"))):
            achados.append(f"{fonte.relative_to(RAIZ)}: {' '.join(m.group(0).split())}")
    assert not achados, (
        "contagem de requisitos escrita à mão no texto; use as macros de "
        "texto/comum/requisitos-contagem.tex:\n" + "\n".join(achados)
    )


# --- Tabelas de essenciais -----------------------------------------------------


def _codigos_da_tabela(rotulo: str, prefixo: str) -> list[str]:
    texto = _sem_comentarios(DESENVOLVIMENTO.read_text(encoding="utf-8"))
    # O rótulo vem em \label ou abrindo a linha, como argumento da tabela contínua.
    inicio = re.compile(rf"(?:\\label|^[ \t]*)\{{{rotulo}\}}", re.MULTILINE).search(texto).start()
    # A tabela que quebra de página não tem tabularx: vale o fim do ambiente.
    fim = re.compile(r"\\end\{(?:tabularx|tabelacontinua)\}").search(texto, inicio).start()
    return re.findall(rf"^\s*({prefixo}\d{{2}})\s*&", texto[inicio:fim], re.MULTILINE)


@pytest.mark.parametrize(
    ("rotulo", "prefixo"),
    [("tab:rf-essenciais", "RF"), ("tab:rnf-essenciais", "RNF")],
)
def test_a_tabela_do_texto_tem_exatamente_os_essenciais(rotulo: str, prefixo: str):
    na_tabela = _codigos_da_tabela(rotulo, prefixo)
    essenciais = {
        codigo
        for codigo, prioridade in gc.requisitos(gc.ler_fonte()).items()
        if re.fullmatch(rf"{prefixo}\d{{2}}", codigo) and prioridade == "Essencial"
    }
    assert len(na_tabela) == len(set(na_tabela)), f"código repetido em {rotulo}"
    assert set(na_tabela) == essenciais, (
        f"{rotulo} diverge da especificação. "
        f"Faltam: {sorted(essenciais - set(na_tabela))}. "
        f"Sobram: {sorted(set(na_tabela) - essenciais)}."
    )
