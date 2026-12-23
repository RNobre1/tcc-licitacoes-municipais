"""PostgreSQL integration tests for register_timing_session_items (Part D of C42 / C34)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.db import connection

from procurement.models import Procurement, RequestedItem
from tests.test_timing_session_draw import _build_synthetic_r3_eval_dir


@pytest.mark.integration
@pytest.mark.django_db(transaction=True)
def test_register_timing_session_items_postgres_end_to_end_and_rollback(tmp_path: Path):
    assert connection.vendor == "postgresql"

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "pg_eval")
    out_dir = eval_dir / "sessao-tempo"
    call_command("draw_timing_session_items", eval_dir=str(eval_dir), output_dir=str(out_dir))
    cadastro_path = out_dir / "cadastro.json"
    rows = json.loads(cadastro_path.read_text(encoding="utf-8"))
    assert len(rows) == 40

    # Inject a strict decimal 12.5 check into the first row while keeping 40 items
    rows[0]["quantity"] = 12.5
    rows[0]["description"] = "Descrição PG  com espaços\ne quebra"
    pg_cadastro = tmp_path / "pg_cadastro.json"
    pg_cadastro.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    call_command("register_timing_session_items", input=str(pg_cadastro))

    procs = list(Procurement.objects.filter(title__startswith="Sessão de tempo —").order_by("id"))
    assert [p.title for p in procs] == [
        "Sessão de tempo — Processo 1",
        "Sessão de tempo — Processo 2",
    ]
    assert all(p.is_demo is False for p in procs)
    assert RequestedItem.objects.filter(procurement__in=procs).count() == 40

    first_item = procs[0].requested_items.order_by("id").first()
    assert first_item is not None
    assert first_item.quantity == Decimal("12.5000")
    assert first_item.description == "Descrição PG  com espaços\ne quebra"

    # Re-running against PostgreSQL must refuse without modifying any row
    with pytest.raises(CommandError, match="Sessão de tempo — Processo 1"):
        call_command("register_timing_session_items", input=str(pg_cadastro))

    assert Procurement.objects.filter(title__startswith="Sessão de tempo —").count() == 2
    assert RequestedItem.objects.filter(procurement__in=procs).count() == 40
