"""Tests for build_judgment_page (Part A4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command


def _sample_pairs(*, rehearsal: bool = False) -> list[dict[str, str]]:
    prefix = "REHEARSAL-" if rehearsal else ""
    return [
        {
            "par": f"{prefix}P0001",
            "item": f"{prefix}I001",
            "consulta": "Caneta esferografica azul ponta media",
            "candidato": "Caneta esferografica azul corpo cristal ponta 1.0mm",
        },
        {
            "par": f"{prefix}P0002",
            "item": f"{prefix}I001",
            "consulta": "Caneta esferografica azul ponta media",
            "candidato": "Caderno espiral 96 folhas capa dura",
        },
        {
            "par": f"{prefix}P0003",
            "item": f"{prefix}I002",
            "consulta": "Papel sulfite A4 75g caixa",
            "candidato": "Resma papel A4 75g/m2 branco 500 folhas",
        },
    ]


def test_build_judgment_page_offline_controls_default_question_and_no_key_fields(tmp_path: Path):
    pairs_path = tmp_path / "pares.json"
    pairs_path.write_text(json.dumps(_sample_pairs(), ensure_ascii=False), encoding="utf-8")

    call_command("build_judgment_page", input=str(pairs_path))

    html_path = tmp_path / "julgamento.html"
    assert html_path.is_file()
    html_text = html_path.read_text(encoding="utf-8")

    # Zero external URLs
    assert "http://" not in html_text
    assert "https://" not in html_text

    # No key fields anywhere in HTML
    for forbidden in (
        "desc_index",
        "labelled",
        "boundary_group",
        "full_groups",
        "sampled_records",
        "ground_truth",
        "chave-nao-abrir",
        "bm25",
    ):
        assert forbidden not in html_text

    # Required controls and answer identifiers
    assert '"sim"' in html_text
    assert '"nao"' in html_text
    assert '"nao_sei"' in html_text
    assert "Não dá para saber" in html_text
    assert 'id="judge"' in html_text
    assert "localStorage" in html_text
    assert "try" in html_text and "catch" in html_text
    assert "position:sticky" in html_text or "position: sticky" in html_text
    assert 'id="exp"' in html_text
    assert 'id="imp"' in html_text
    assert "mesmo produto" in html_text
    # Default has only the question (no extra guide section class or custom guide rules)
    assert 'id="custom-guide"' not in html_text

    # Pool provenance hash embedded and included in exported payload (without key leaks)
    from evaluation.battery.judgment_page import compute_pairs_sha256

    expected_pool_sha = compute_pairs_sha256(_sample_pairs())
    assert "POOL_SHA256" in html_text
    assert expected_pool_sha in html_text
    assert "pool_sha256: POOL_SHA256" in html_text


def test_build_judgment_page_includes_guide_text_and_escapes_html(tmp_path: Path):
    pairs_path = tmp_path / "pares-amostra.json"
    pairs_path.write_text(json.dumps(_sample_pairs(), ensure_ascii=False), encoding="utf-8")

    guide_path = tmp_path / "guia.txt"
    guide_text = (
        "Regra 1: comparar o produto e a especificacao tecnica.\n"
        "Regra 2: marcar nao_sei quando a especificacao estiver ausente <exemplo>.\n"
    )
    guide_path.write_text(guide_text, encoding="utf-8")

    call_command("build_judgment_page", str(pairs_path), guide=str(guide_path))

    out_html = tmp_path / "julgamento-amostra.html"
    assert out_html.is_file()
    html_text = out_html.read_text(encoding="utf-8")
    assert "Regra 1: comparar o produto e a especificacao tecnica." in html_text
    assert (
        "Regra 2: marcar nao_sei quando a especificacao estiver ausente &lt;exemplo&gt;."
        in html_text
    )
    assert 'id="custom-guide"' in html_text


def test_build_judgment_page_marks_rehearsal_and_rejects_extra_keys(tmp_path: Path):
    reh_path = tmp_path / "pares.json"
    reh_path.write_text(
        json.dumps(_sample_pairs(rehearsal=True), ensure_ascii=False), encoding="utf-8"
    )
    call_command("build_judgment_page", input=str(reh_path))
    reh_html = (tmp_path / "julgamento.html").read_text(encoding="utf-8")
    assert "ENSAIO" in reh_html

    bad_pairs = _sample_pairs()
    bad_pairs[0]["labelled"] = True  # type: ignore[assignment]
    bad_path = tmp_path / "bad_pares.json"
    bad_path.write_text(json.dumps(bad_pairs), encoding="utf-8")
    with pytest.raises(CommandError, match="keys"):
        call_command("build_judgment_page", input=str(bad_path))
