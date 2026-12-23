"""Tests for register_timing_session_items management command (Part D of C42 / C34)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from ingestion.units import canonicalize_unit
from procurement.models import Procurement, RequestedItem
from tests.test_timing_session_draw import _build_synthetic_r3_eval_dir

pytestmark = pytest.mark.django_db


def _write_cadastro(path: Path, rows: list[dict]) -> Path:
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_register_timing_session_items_creates_two_procurements_with_all_40_items_in_order(
    tmp_path: Path, capsys
):
    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "eval_src")
    out_dir = eval_dir / "sessao-tempo"
    call_command("draw_timing_session_items", eval_dir=str(eval_dir), output_dir=str(out_dir))
    capsys.readouterr()

    cadastro_path = out_dir / "cadastro.json"
    rows = json.loads(cadastro_path.read_text(encoding="utf-8"))
    assert len(rows) == 40

    # Shuffle input order to verify command still registers items ordered by report item number
    reversed_rows = list(reversed(rows))
    shuffled_path = _write_cadastro(tmp_path / "cadastro_shuffled.json", reversed_rows)

    call_command("register_timing_session_items", input=str(shuffled_path))
    stdout_text = capsys.readouterr().out

    # Stdout prints counts and item numbers, never item descriptions
    assert "SEGREDO_SPEC" not in stdout_text
    assert "40" in stdout_text
    assert "2" in stdout_text

    procs = list(Procurement.objects.order_by("id"))
    assert [p.title for p in procs] == [
        "Sessão de tempo — Processo 1",
        "Sessão de tempo — Processo 2",
    ]
    assert all(p.is_demo is False for p in procs)

    p1_items = list(procs[0].requested_items.order_by("id"))
    p2_items = list(procs[1].requested_items.order_by("id"))
    assert len(p1_items) == 17
    assert len(p2_items) == 23
    assert len(p1_items) + len(p2_items) == 40

    expected_by_proc = {
        "Processo 1": sorted(
            [r for r in rows if r["procurement"] == "Processo 1"], key=lambda r: r["item"]
        ),
        "Processo 2": sorted(
            [r for r in rows if r["procurement"] == "Processo 2"], key=lambda r: r["item"]
        ),
    }

    for proc_label, db_items in (("Processo 1", p1_items), ("Processo 2", p2_items)):
        for expected_row, db_item in zip(expected_by_proc[proc_label], db_items, strict=True):
            assert db_item.short_description == expected_row["short_description"]
            assert db_item.description == expected_row["description"]
            assert "  linha1\nlinha2" in db_item.description
            assert db_item.quantity == Decimal(str(expected_row["quantity"]))
            stored_key = db_item.unit
            assert stored_key == canonicalize_unit(expected_row["unit"]).canonical_key
            assert db_item.requesting_department == ""


def test_register_timing_session_items_quantity_12_5_and_json_float_without_imprecision(
    tmp_path: Path, capsys
):
    rows = [
        {
            "procurement": "Processo 1",
            "item": 20,
            "short_description": "Item decimal texto",
            "description": "Texto com  dois espaços\ne quebra de linha",
            "quantity": "12.5",
            "unit": "  unid. ",
        },
        {
            "procurement": "Processo 1",
            "item": 5,
            "short_description": "Item decimal float JSON",
            "description": "Outro item",
            "quantity": 0.1,
            "unit": "CAIXA\n",
        },
        {
            "procurement": "Processo 2",
            "item": 1,
            "short_description": "Item milhar com ponto",
            "description": "Detalhe  interno",
            "quantity": "3.125",
            "unit": "KG",
        },
    ]
    cadastro_path = _write_cadastro(tmp_path / "cadastro.json", rows)

    call_command("register_timing_session_items", str(cadastro_path))
    capsys.readouterr()

    p1 = Procurement.objects.get(title="Sessão de tempo — Processo 1")
    p2 = Procurement.objects.get(title="Sessão de tempo — Processo 2")

    p1_items = list(p1.requested_items.order_by("id"))
    assert len(p1_items) == 2
    # Item 5 was listed second in JSON, but ordered first by report item number!
    assert p1_items[0].short_description == "Item decimal float JSON"
    assert p1_items[0].quantity == Decimal("0.1000")
    p1_unit_0 = p1_items[0].unit
    assert p1_unit_0 == "CAT:CX"

    assert p1_items[1].short_description == "Item decimal texto"
    assert p1_items[1].description == "Texto com  dois espaços\ne quebra de linha"
    assert p1_items[1].quantity == Decimal("12.5000")
    assert p1_items[1].quantity != Decimal("125")
    p1_unit_1 = p1_items[1].unit
    assert p1_unit_1 == "CAT:UN"

    p2_item = p2.requested_items.get()
    assert p2_item.quantity == Decimal("3125")
    p2_unit_0 = p2_item.unit
    assert p2_unit_0 == "CAT:KG"


def test_register_timing_session_items_dry_run_validates_without_writing(tmp_path: Path, capsys):
    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "eval_dry")
    out_dir = eval_dir / "sessao-tempo"
    call_command("draw_timing_session_items", eval_dir=str(eval_dir), output_dir=str(out_dir))
    capsys.readouterr()

    call_command(
        "register_timing_session_items",
        input=str(out_dir / "cadastro.json"),
        dry_run=True,
    )
    stdout_text = capsys.readouterr().out

    assert "40" in stdout_text
    assert "SEGREDO_SPEC" not in stdout_text
    assert Procurement.objects.count() == 0
    assert RequestedItem.objects.count() == 0


def test_register_timing_session_items_refuses_existing_title_and_leaves_db_untouched(
    tmp_path: Path,
):
    existing_proc = Procurement.objects.create(title="Sessão de tempo — Processo 1", is_demo=False)
    RequestedItem.objects.create(
        procurement=existing_proc,
        description="Item pré-existente",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )

    cadastro_path = _write_cadastro(
        tmp_path / "cadastro.json",
        [
            {
                "procurement": "Processo 2",
                "item": 1,
                "short_description": "Novo",
                "description": "Item processo 2",
                "quantity": "5",
                "unit": "UN",
            },
            {
                "procurement": "Processo 1",
                "item": 2,
                "short_description": "Conflito",
                "description": "Item conflito",
                "quantity": "3",
                "unit": "UN",
            },
        ],
    )

    with pytest.raises(CommandError, match="Sessão de tempo — Processo 1"):
        call_command("register_timing_session_items", input=str(cadastro_path))

    assert Procurement.objects.count() == 1
    assert RequestedItem.objects.count() == 1
    assert not Procurement.objects.filter(title="Sessão de tempo — Processo 2").exists()

    with pytest.raises(CommandError, match="Sessão de tempo — Processo 1"):
        call_command("register_timing_session_items", input=str(cadastro_path), dry_run=True)


@pytest.mark.parametrize(
    ("bad_unit", "expected_fragment"),
    [
        ("UNIDADE_INEXISTENTE_XYZ", "UNIDADE_INEXISTENTE_XYZ"),
        ("lt", "lt"),
        ("   ", "'   '"),
    ],
)
def test_register_timing_session_items_refuses_unrecognized_unit_with_item_and_spelling(
    tmp_path: Path, bad_unit: str, expected_fragment: str
):
    cadastro_path = _write_cadastro(
        tmp_path / "cadastro_bad_unit.json",
        [
            {
                "procurement": "Processo 1",
                "item": 10,
                "short_description": "Válido",
                "description": "SEGREDO_VALIDO",
                "quantity": "2",
                "unit": "UN",
            },
            {
                "procurement": "Processo 2",
                "item": 47,
                "short_description": "Unidade inválida",
                "description": "SEGREDO_NAO_VAZAR",
                "quantity": "5",
                "unit": bad_unit,
            },
        ],
    )

    with pytest.raises(CommandError) as exc_info:
        call_command("register_timing_session_items", input=str(cadastro_path))

    msg = str(exc_info.value)
    assert "47" in msg
    assert expected_fragment in msg
    assert "SEGREDO_NAO_VAZAR" not in msg
    assert Procurement.objects.count() == 0
    assert RequestedItem.objects.count() == 0


@pytest.mark.parametrize(
    "bad_override",
    [
        {"description": "   "},
        {"short_description": "x" * 256},
        {"quantity": "0"},
        {"quantity": "-2.5"},
        {"quantity": "1.23456"},
        {"quantity": "abc"},
    ],
)
def test_register_timing_session_items_refuses_form_validation_errors_atomically(
    tmp_path: Path, bad_override: dict
):
    valid_row = {
        "procurement": "Processo 1",
        "item": 1,
        "short_description": "Item bom",
        "description": "Descrição válida",
        "quantity": "4",
        "unit": "UN",
    }
    bad_row = {
        "procurement": "Processo 2",
        "item": 9,
        "short_description": "Curta",
        "description": "SEGREDO_DESCRICAO_DO_ERRO",
        "quantity": "2",
        "unit": "KG",
        **bad_override,
    }
    cadastro_path = _write_cadastro(tmp_path / "cadastro_bad_form.json", [valid_row, bad_row])

    with pytest.raises(CommandError, match="9"):
        call_command("register_timing_session_items", input=str(cadastro_path))

    assert Procurement.objects.count() == 0
    assert RequestedItem.objects.count() == 0


def test_register_timing_session_items_rolls_back_mid_transaction_failure(
    tmp_path: Path, monkeypatch
):
    cadastro_path = _write_cadastro(
        tmp_path / "cadastro_rollback.json",
        [
            {
                "procurement": "Processo 1",
                "item": 1,
                "short_description": "Item 1",
                "description": "Descrição item 1",
                "quantity": "2",
                "unit": "UN",
            },
            {
                "procurement": "Processo 2",
                "item": 2,
                "short_description": "Item 2",
                "description": "Descrição item 2",
                "quantity": "3",
                "unit": "KG",
            },
        ],
    )

    real_save = RequestedItem.save
    calls = 0

    def fail_on_second_item(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("Simulated mid-batch DB failure")
        return real_save(self, *args, **kwargs)

    monkeypatch.setattr(RequestedItem, "save", fail_on_second_item)

    with pytest.raises(RuntimeError, match="Simulated mid-batch DB failure"):
        call_command("register_timing_session_items", input=str(cadastro_path))

    assert Procurement.objects.count() == 0
    assert RequestedItem.objects.count() == 0


def test_d2_screen_number_matches_itens_json_item_for_same_description(tmp_path: Path, client):
    from html.parser import HTMLParser

    from django.urls import reverse

    from evaluation.benchmark import compose_query_text

    class _TableParser(HTMLParser):
        """Reads each body row of the items table: number, name and full description."""

        def __init__(self) -> None:
            super().__init__()
            self.in_tbody = False
            self.in_cell = False
            self.in_name = False
            self.row_cells: list[str] = []
            self.cell_text: list[str] = []
            self.name_text: list[str] = []
            self.row_name = ""
            self.row_description = ""
            self.items: list[tuple[str, str, str]] = []

        def handle_starttag(self, tag: str, attrs) -> None:
            attributes = dict(attrs)
            if tag == "tbody":
                self.in_tbody = True
            elif self.in_tbody and tag == "tr":
                self.row_cells = []
                self.row_name = ""
                self.row_description = ""
            elif self.in_tbody and tag == "td":
                self.in_cell = True
                self.cell_text = []
                if attributes.get("class") == "item-cell":
                    self.row_description = attributes.get("title") or ""
            elif self.in_cell and tag == "strong" and attributes.get("class") == "item-name":
                self.in_name = True
                self.name_text = []

        def handle_endtag(self, tag: str) -> None:
            if tag == "tbody":
                self.in_tbody = False
            elif self.in_tbody and tag == "td":
                self.in_cell = False
                self.row_cells.append("".join(self.cell_text).strip())
            elif self.in_name and tag == "strong":
                self.in_name = False
                self.row_name = "".join(self.name_text).strip()
            elif self.in_tbody and tag == "tr" and self.row_cells:
                # Columns: Nº | Item | Quantidade | Unidade | Valor estimado | Pendências | Ações
                self.items.append((self.row_cells[0], self.row_name, self.row_description))

        def handle_data(self, data: str) -> None:
            if self.in_name:
                self.name_text.append(data)
            if self.in_cell:
                self.cell_text.append(data)

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "d2_e2e")
    out_dir = eval_dir / "sessao-tempo"
    call_command("draw_timing_session_items", eval_dir=str(eval_dir), output_dir=str(out_dir))

    itens = json.loads((out_dir / "itens.json").read_text(encoding="utf-8"))
    call_command("register_timing_session_items", input=str(out_dir / "cadastro.json"))

    expected_by_proc_and_desc = {
        (row["procurement"], row["description"]): row["item"] for row in itens
    }
    assert len(expected_by_proc_and_desc) == 40

    seen_pairs: set[tuple[str, str]] = set()
    for proc_label in ("Processo 1", "Processo 2"):
        proc = Procurement.objects.get(title=f"Sessão de tempo — {proc_label}")
        resp = client.get(reverse("procurement:detail", args=[proc.id]))
        assert resp.status_code == 200
        parser = _TableParser()
        parser.feed(resp.content.decode("utf-8"))
        assert len(parser.items) == (17 if proc_label == "Processo 1" else 23)
        for screen_num, screen_short, screen_desc in parser.items:
            composed = compose_query_text(screen_short, screen_desc)
            assert (proc_label, composed) in expected_by_proc_and_desc
            assert screen_num == expected_by_proc_and_desc[(proc_label, composed)]
            seen_pairs.add((proc_label, composed))

    assert len(seen_pairs) == 40


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1.650", "1.650"),
        ("30.000", "30.000"),
        ("2.352", "2.352"),
        ("1.234.567", "1.234.567"),
        ("3.125", "3.125"),
        ("510", "510"),
        ("12.5", "12,50"),
    ],
)
def test_format_quantity_for_form_passes_thousands_and_converts_report_decimals(raw, expected):
    from procurement.management.commands.register_timing_session_items import (
        _format_quantity_for_form,
    )

    assert _format_quantity_for_form(raw) == expected


def test_register_reads_report_thousands_as_thousands_not_decimals(tmp_path: Path, capsys):
    rows = [
        {
            "procurement": "Processo 1",
            "item": 1,
            "short_description": "Milhar um",
            "description": "Item de mil seiscentos e cinquenta",
            "quantity": "1.650",
            "unit": "unid.",
        },
        {
            "procurement": "Processo 1",
            "item": 2,
            "short_description": "Quinhentos e dez",
            "description": "Item de quinhentas e dez unidades",
            "quantity": "510",
            "unit": "unid.",
        },
        {
            "procurement": "Processo 2",
            "item": 1,
            "short_description": "Trinta mil",
            "description": "Item de trinta mil",
            "quantity": "30.000",
            "unit": "KG",
        },
        {
            "procurement": "Processo 2",
            "item": 2,
            "short_description": "Dois mil",
            "description": "Item de dois mil trezentos e cinquenta e dois",
            "quantity": "2.352",
            "unit": "KG",
        },
    ]
    cadastro_path = _write_cadastro(tmp_path / "cadastro_milhar.json", rows)

    call_command("register_timing_session_items", str(cadastro_path))
    capsys.readouterr()

    p1_items = list(
        Procurement.objects.get(title="Sessão de tempo — Processo 1").requested_items.order_by("id")
    )
    p2_items = list(
        Procurement.objects.get(title="Sessão de tempo — Processo 2").requested_items.order_by("id")
    )
    assert [item.quantity for item in p1_items] == [Decimal("1650"), Decimal("510")]
    assert [item.quantity for item in p2_items] == [Decimal("30000"), Decimal("2352")]
