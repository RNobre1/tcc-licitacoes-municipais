"""Trabalho apresentado em evento: a referência nomeia o evento.

O guia da UFOPA, com a NBR 6023, pede nesta ordem: "In:", nome do evento, número
quando houver, ano, cidade, e só então o título dos anais. Sem o nome, o estilo
imprimia apenas a cidade, como em "In: Atlanta. PROCEEDINGS of the ...".

Cada entrada de ``refs.bib`` que informa a cidade do evento (``venue``) tem de
informar também o nome (``eventtitle``) e o ano (``conference-year``).
"""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
REFS = RAIZ / "texto" / "comum" / "refs.bib"

CAMPOS_DO_EVENTO = ("eventtitle", "conference-year")
_ENTRADA = re.compile(r"^@(\w+)\{([^,\s]+),(.*?)^\}", re.DOTALL | re.MULTILINE)
_CAMPO = re.compile(r"^\s*([\w-]+)\s*=", re.MULTILINE)


def _eventos_sem_nome(bib: str) -> list[str]:
    faltas = []
    for tipo, chave, corpo in _ENTRADA.findall(bib):
        campos = {c.lower() for c in _CAMPO.findall(corpo)}
        if tipo.lower() != "inproceedings" or "venue" not in campos:
            continue
        faltas += [f"{chave}: falta {c}" for c in CAMPOS_DO_EVENTO if c not in campos]
    return faltas


def test_cidade_do_evento_vem_com_o_nome_e_o_ano():
    assert _eventos_sem_nome(REFS.read_text(encoding="utf-8")) == []


def test_contraprova_a_regra_acusa_a_cidade_sozinha():
    so_cidade = "@inproceedings{x,\n  title = {T},\n  venue = {Atlanta},\n}\n"
    assert _eventos_sem_nome(so_cidade) == ["x: falta eventtitle", "x: falta conference-year"]
    completa = so_cidade.replace(
        "  venue", "  eventtitle = {Simpósio},\n  conference-year = {2010},\n  venue"
    )
    assert _eventos_sem_nome(completa) == []
    assert _eventos_sem_nome("@article{y,\n  venue = {Atlanta},\n}\n") == []
