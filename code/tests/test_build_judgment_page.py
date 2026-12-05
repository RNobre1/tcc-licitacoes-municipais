"""Tests for build_judgment_page (Part A4)."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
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


class _TagAndGuideParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self._in_guide = False
        self.guide_text_parts: list[str] = []
        self.guide_child_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag.lower())
        attr_map = dict(attrs)
        if tag.lower() == "section" and attr_map.get("id") == "custom-guide":
            self._in_guide = True
        elif self._in_guide:
            self.guide_child_tags.append(tag.lower())

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "section" and self._in_guide:
            self._in_guide = False

    def handle_data(self, data: str) -> None:
        if self._in_guide:
            self.guide_text_parts.append(data)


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


def test_build_judgment_page_escapes_script_injection_placeholders_and_guide_data(tmp_path: Path):
    """Cover F2 (script comments), F3 (placeholders), and F4 (guide __DATA__)."""
    from evaluation.battery.judgment_page import build_judgment_page

    placeholders = (
        "__STORAGE_KEY__ __IS_REHEARSAL__ __POOL_SHA256__ __EXPORT_NAME__ "
        "__TITLE__ __HEADING__ __REHEARSAL_BANNER__ __GUIDE_BLOCK__ __DATA__"
    )
    adversarial_pairs = [
        {
            "par": "P0001",
            "item": "I001",
            "consulta": f"Consulta <!--<ScRiPt> <!-- <ScRiPt src=x> </script> {placeholders}",
            "candidato": "<!--<ScRiPt>",
        },
        {
            "par": "P0002",
            "item": "I001",
            "consulta": f"Consulta <!--<ScRiPt> <!-- <ScRiPt src=x> </script> {placeholders}",
            "candidato": "<!-- <ScRiPt src=x>",
        },
        {
            "par": "P0003",
            "item": "I001",
            "consulta": f"Consulta {placeholders}",
            "candidato": (
                f"<img src=x onerror=window.xss=1> </script> & > \u2028\u2029 {placeholders}"
            ),
        },
    ]
    pairs_path = tmp_path / "pares.json"
    pairs_path.write_text(json.dumps(adversarial_pairs, ensure_ascii=False), encoding="utf-8")

    guide_path = tmp_path / "guia_data.txt"
    guide_path.write_text("Manual literal __DATA__ e __STORAGE_KEY__", encoding="utf-8")

    build_judgment_page(pairs_path=pairs_path, guide_path=guide_path)
    html_text = (tmp_path / "julgamento.html").read_text(encoding="utf-8")

    # F2: Exactly one <script> opening and one </script> closing tag (no premature break-out)
    assert len(re.findall(r"<script\b", html_text, flags=re.IGNORECASE)) == 1
    assert len(re.findall(r"</script\b", html_text, flags=re.IGNORECASE)) == 1

    match = re.search(r"const PAIRS = (?P<data>.*?);\nconst KEY = ", html_text, flags=re.DOTALL)
    assert match is not None
    raw_json_slice = match.group("data")
    assert "<" not in raw_json_slice
    assert ">" not in raw_json_slice
    assert "&" not in raw_json_slice
    assert "\u2028" not in raw_json_slice
    assert "\u2029" not in raw_json_slice

    # F2 + F3: Round-trip parsed JSON preserves every character verbatim in consulta & candidato
    parsed_pairs = json.loads(raw_json_slice)
    assert parsed_pairs == adversarial_pairs

    # F4: Guide with literal __DATA__ displays literal __DATA__ and creates no element (no <img>)
    parser = _TagAndGuideParser()
    parser.feed(html_text)
    assert "img" not in parser.tags
    assert parser.guide_child_tags == []
    assert "".join(parser.guide_text_parts) == "Manual literal __DATA__ e __STORAGE_KEY__"


def test_build_judgment_page_refuses_when_key_exists_in_pairs_or_page_folder(tmp_path: Path):
    from evaluation.battery.judgment_page import build_judgment_page

    pairs_dir = tmp_path / "pairs"
    pairs_dir.mkdir()
    pairs_path = pairs_dir / "pares.json"
    pairs_path.write_text(json.dumps(_sample_pairs(), ensure_ascii=False), encoding="utf-8")

    # 1. Key directly inside page folder (same folder as output HTML)
    page_dir_eq = tmp_path / "page_eq"
    page_dir_eq.mkdir()
    (page_dir_eq / "chave-nao-abrir.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="chave-nao-abrir.json"):
        build_judgment_page(pairs_path=pairs_path, output_path=page_dir_eq / "julgamento.html")

    # 2. Key inside a nested subdirectory of page folder
    page_dir_nested = tmp_path / "page_nested"
    (page_dir_nested / "sub").mkdir(parents=True)
    (page_dir_nested / "sub" / "chave-nao-abrir.json").write_text("{}", encoding="utf-8")
    with pytest.raises(CommandError, match="chave-nao-abrir.json"):
        call_command(
            "build_judgment_page",
            input=str(pairs_path),
            output=str(page_dir_nested / "julgamento.html"),
        )

    # 3. Key inside pairs folder
    clean_page_dir = tmp_path / "page_clean"
    clean_page_dir.mkdir()
    (pairs_dir / "chave-nao-abrir.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="chave-nao-abrir.json"):
        build_judgment_page(pairs_path=pairs_path, output_path=clean_page_dir / "julgamento.html")
