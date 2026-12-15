"""Gera as contagens de requisitos citadas no texto, a partir da especificação.

`docs/requisitos/README.md` é a **fonte única** das regras de negócio e dos
requisitos. O texto do TCC diz quantos são, e esses números saem daqui, por
extenso, como macros em `texto/comum/requisitos-contagem.tex`. Nada ali se edita
à mão: mude a especificação e regere.

    python scripts/gerar_contagem_requisitos.py

O teste `tests/test_contagem_requisitos.py` compara o disco com o gerado e varre
o texto atrás de contagem escrita à mão.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FONTE = RAIZ / "docs" / "requisitos" / "README.md"
DESTINO = RAIZ / "texto" / "comum" / "requisitos-contagem.tex"

PRIORIDADES = ("Essencial", "Importante", "Desejável")

_UNIDADES = ("", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove")
_DEZ_A_DEZENOVE = (
    "dez",
    "onze",
    "doze",
    "treze",
    "quatorze",
    "quinze",
    "dezesseis",
    "dezessete",
    "dezoito",
    "dezenove",
)
_DEZENAS = (
    "",
    "",
    "vinte",
    "trinta",
    "quarenta",
    "cinquenta",
    "sessenta",
    "setenta",
    "oitenta",
    "noventa",
)
_FEMININO = {"um": "uma", "dois": "duas"}

# Uma linha de requisito é reconhecida pela coluna de prioridade, e não pelo
# começo do enunciado: há requisitos escritos do ponto de vista do usuário ("O
# usuário pode..."), e outras tabelas da especificação também começam por um
# código de requisito, mas terminam em texto livre.
_REQUISITO = re.compile(
    r"^\|\s*(RNF\d{2}|RF\d{2})\s*\|.*\|\s*(" + "|".join(PRIORIDADES) + r")\s*\|\s*$"
)
# A regra de negócio não tem coluna de prioridade. Ela só é lida dentro da sua
# seção, porque a matriz de rastreabilidade também tem linhas que começam por RN.
_REGRA = re.compile(r"^\|\s*(RN\d{2})\s*\|")
_SECAO = re.compile(r"^##\s+(?:\d+\.\s*)?(.*?)\s*$")


def por_extenso(numero: int, *, feminino: bool) -> str:
    """Cardinal de 1 a 99 por extenso, concordando com o gênero do substantivo."""
    if not 1 <= numero <= 99:
        raise ValueError(f"{numero} fora da faixa de 1 a 99")
    if 10 <= numero <= 19:
        return _DEZ_A_DEZENOVE[numero - 10]
    dezena, unidade = divmod(numero, 10)
    nome_unidade = _UNIDADES[unidade]
    if feminino:
        nome_unidade = _FEMININO.get(nome_unidade, nome_unidade)
    partes = [p for p in (_DEZENAS[dezena], nome_unidade) if p]
    return " e ".join(partes)


def requisitos(markdown: str) -> dict[str, str | None]:
    """Código de cada regra e de cada requisito, com a prioridade (None para regra)."""
    lidos: dict[str, str | None] = {}

    def guardar(codigo: str, prioridade: str | None) -> None:
        if codigo in lidos:
            raise ValueError(f"{codigo} aparece duas vezes na especificação")
        lidos[codigo] = prioridade

    secao = ""
    for linha in markdown.splitlines():
        if m := _SECAO.match(linha):
            secao = m.group(1).lower()
            continue
        if m := _REQUISITO.match(linha):
            guardar(m.group(1), m.group(2))
        elif secao == "regras de negócio" and (m := _REGRA.match(linha)):
            guardar(m.group(1), None)
    return lidos


def contagem(markdown: str) -> dict[str, int]:
    lidos = requisitos(markdown)

    def conta(prefixo: str, *, so_essenciais: bool = False) -> int:
        return sum(
            1
            for codigo, prioridade in lidos.items()
            if re.fullmatch(rf"{prefixo}\d{{2}}", codigo)
            and (not so_essenciais or prioridade == "Essencial")
        )

    return {
        "regras": conta("RN"),
        "funcionais": conta("RF"),
        "nao_funcionais": conta("RNF"),
        "funcionais_essenciais": conta("RF", so_essenciais=True),
        "nao_funcionais_essenciais": conta("RNF", so_essenciais=True),
    }


# Macro → (chave da contagem, o substantivo é feminino?)
MACROS = {
    "TotalRegrasDeNegocio": ("regras", True),
    "TotalRequisitosFuncionais": ("funcionais", False),
    "TotalRequisitosNaoFuncionais": ("nao_funcionais", False),
    "EssenciaisFuncionais": ("funcionais_essenciais", False),
    "EssenciaisNaoFuncionais": ("nao_funcionais_essenciais", False),
}


def gerar_tex(markdown: str) -> str:
    numeros = contagem(markdown)
    linhas = [
        "% Gerado por scripts/gerar_contagem_requisitos.py a partir de",
        "% docs/requisitos/README.md. Não edite: mude a especificação e regere.",
        "",
    ]
    for macro, (chave, feminino) in MACROS.items():
        valor = por_extenso(numeros[chave], feminino=feminino)
        linhas.append(rf"\newcommand{{\{macro}}}{{{valor}}}")
    return "\n".join(linhas) + "\n"


def ler_fonte() -> str:
    return FONTE.read_text(encoding="utf-8")


def main() -> int:
    if not FONTE.is_file():
        print(f"não encontrei a fonte: {FONTE}", file=sys.stderr)
        return 1
    DESTINO.write_text(gerar_tex(ler_fonte()), encoding="utf-8")
    print(f"escrito {DESTINO.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
