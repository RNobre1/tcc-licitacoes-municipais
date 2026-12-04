import gzip
import hashlib
import io
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command

from evaluation.benchmark import ALLOWED_MODALITIES
from ingestion.models import PublicItem


def _create_public_item(
    *,
    seq: int,
    description: str,
    modality: int = 6,
    published_on: date = date(2025, 6, 15),
) -> PublicItem:
    return PublicItem.objects.create(
        cnpj="00000000000000",
        year=2025,
        purchase_sequence=seq,
        item_number=1,
        description=description,
        unit="UNIDADE",
        unit_normalized="unidade",
        quantity=Decimal("1.0000"),
        estimated_unit_price=Decimal("10.0000"),
        awarded_unit_price=None,
        secret_budget=False,
        published_on=published_on,
        agency_name="Test Agency",
        agency_cnpj="00000000000000",
        state="PA",
        modality=modality,
        item_kind="product",
    )


@pytest.mark.integration
@pytest.mark.django_db
def test_export_excludes_empty_and_disallowed_modalities_and_has_no_date_filter(tmp_path: Path):
    _create_public_item(seq=1, description="", modality=6)
    _create_public_item(seq=2, description="Disallowed modality 5", modality=5)
    _create_public_item(seq=3, description="Disallowed modality 9", modality=9)
    _create_public_item(
        seq=4,
        description="Allowed old item",
        modality=ALLOWED_MODALITIES[0],
        published_on=date(2020, 1, 1),
    )
    _create_public_item(
        seq=5,
        description="Allowed newer item",
        modality=ALLOWED_MODALITIES[1],
        published_on=date(2026, 11, 20),
    )
    _create_public_item(
        seq=6,
        description="Allowed third modality",
        modality=ALLOWED_MODALITIES[2],
        published_on=date(2024, 3, 10),
    )

    out_path = tmp_path / "descriptions.jsonl.gz"
    out = io.StringIO()
    call_command("export_public_descriptions", output=str(out_path), stdout=out)

    with gzip.open(out_path, "rt", encoding="utf-8", newline="\n") as fh:
        rows = [json.loads(line) for line in fh]

    assert [row["t"] for row in rows] == [
        "Allowed newer item",
        "Allowed old item",
        "Allowed third modality",
    ]
    assert [row["i"] for row in rows] == [0, 1, 2]


@pytest.mark.integration
@pytest.mark.django_db
def test_export_collapses_exact_duplicates_without_stripping_or_folding(tmp_path: Path):
    _create_public_item(seq=1, description="Caneta Azul", modality=6)
    _create_public_item(seq=2, description="Caneta Azul", modality=7)
    _create_public_item(seq=3, description="Caneta Azul ", modality=6)
    _create_public_item(seq=4, description="caneta azul", modality=8)

    out_path = tmp_path / "descriptions.jsonl.gz"
    call_command("export_public_descriptions", output=str(out_path))

    with gzip.open(out_path, "rt", encoding="utf-8", newline="\n") as fh:
        rows = [json.loads(line) for line in fh]

    assert [row["t"] for row in rows] == [
        "Caneta Azul",
        "Caneta Azul ",
        "caneta azul",
    ]
    assert [row["i"] for row in rows] == [0, 1, 2]


@pytest.mark.integration
@pytest.mark.django_db
def test_export_uses_c_byte_order_collation_and_preserves_utf8(tmp_path: Path):
    # Under locale collations like en_US.utf8, 'a'/'A'/'á'/'Á' sort before 'B'.
    # Under C (byte order), ASCII uppercase ('A', 'B') < lowercase ('a', 'b') < UTF-8 ('Á', 'á').
    inputs = ["b", "B", "a", "A", "á", "Á"]
    for idx, text in enumerate(inputs, start=1):
        _create_public_item(seq=idx, description=text, modality=6)

    out_path = tmp_path / "descriptions.jsonl.gz"
    call_command("export_public_descriptions", output=str(out_path))

    raw_uncompressed = gzip.decompress(out_path.read_bytes()).decode("utf-8")
    assert "\\u00e1" not in raw_uncompressed
    assert "á" in raw_uncompressed

    rows = [json.loads(line) for line in raw_uncompressed.splitlines()]
    assert [row["t"] for row in rows] == sorted(inputs, key=lambda s: s.encode("utf-8"))
    assert [row["i"] for row in rows] == list(range(len(inputs)))


@pytest.mark.integration
@pytest.mark.django_db
def test_export_manifest_hashes_and_deterministic_bytes(tmp_path: Path):
    _create_public_item(seq=1, description="Papel A4", modality=6)
    _create_public_item(seq=2, description="Toner preto", modality=7)

    out_a = tmp_path / "run_a" / "descriptions.jsonl.gz"
    out_b = tmp_path / "run_b" / "descriptions.jsonl.gz"

    call_command("export_public_descriptions", output=str(out_a))
    call_command("export_public_descriptions", output=str(out_b))

    bytes_a = out_a.read_bytes()
    bytes_b = out_b.read_bytes()
    assert bytes_a == bytes_b

    # Gzip header: bytes 4..8 are mtime (must be 0), byte 3 bit 3 (0x08) is FNAME (must be 0)
    assert bytes_a[4:8] == b"\x00\x00\x00\x00"
    assert (bytes_a[3] & 0x08) == 0

    manifest_path = Path(f"{out_a}.manifest.json")
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["format"] == 1
    assert manifest["rows"] == 2
    assert manifest["file_sha256"] == hashlib.sha256(bytes_a).hexdigest()
    assert manifest["content_sha256"] == hashlib.sha256(gzip.decompress(bytes_a)).hexdigest()
    assert "publicitem" in manifest["source"].lower()
    assert manifest["order"] == 'description COLLATE "C" ascending'
    parsed_dt = datetime.fromisoformat(manifest["created_at"])
    assert parsed_dt.utcoffset() is not None
    assert parsed_dt.utcoffset().total_seconds() == 0


@pytest.mark.integration
@pytest.mark.django_db
def test_export_refuses_existing_without_overwrite_and_leaves_no_tmp(tmp_path: Path):
    _create_public_item(seq=1, description="Item 1", modality=6)
    out_path = tmp_path / "descriptions.jsonl.gz"
    out_path.write_bytes(b"existing-content")

    with pytest.raises(CommandError, match="exists"):
        call_command("export_public_descriptions", output=str(out_path))

    assert out_path.read_bytes() == b"existing-content"
    assert not Path(f"{out_path}.tmp").exists()

    call_command("export_public_descriptions", output=str(out_path), overwrite=True)
    assert out_path.read_bytes() != b"existing-content"
    assert not Path(f"{out_path}.tmp").exists()
    assert not Path(f"{out_path}.manifest.json.tmp").exists()


@pytest.mark.integration
@pytest.mark.django_db
def test_export_cleans_tmp_on_failure(tmp_path: Path):
    from evaluation.battery.export import export_public_descriptions

    _create_public_item(seq=1, description="Item 1", modality=6)
    out_path = tmp_path / "descriptions.jsonl.gz"

    with (
        patch("evaluation.battery.export.json.dumps", side_effect=RuntimeError("boom")),
        pytest.raises(RuntimeError, match="boom"),
    ):
        export_public_descriptions(out_path)

    assert not out_path.exists()
    assert not Path(f"{out_path}.tmp").exists()
    assert not Path(f"{out_path}.manifest.json").exists()


@pytest.mark.integration
@pytest.mark.django_db
def test_export_overwrite_midway_failure_preserves_existing_file(tmp_path: Path):
    from evaluation.battery.export import export_public_descriptions

    _create_public_item(seq=1, description="Item 1", modality=6)
    _create_public_item(seq=2, description="Item 2", modality=6)

    out_path = tmp_path / "descriptions.jsonl.gz"
    out_path.write_bytes(b"previous-valid-archive")
    manifest_path = Path(f"{out_path}.manifest.json")
    manifest_path.write_text('{"rows": 99}\n', encoding="utf-8")

    real_dumps = json.dumps
    calls = 0

    def fail_on_second_row(obj, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("midway-boom")
        return real_dumps(obj, **kwargs)

    with (
        patch("evaluation.battery.export.json.dumps", side_effect=fail_on_second_row),
        pytest.raises(RuntimeError, match="midway-boom"),
    ):
        export_public_descriptions(out_path, overwrite=True)

    assert out_path.read_bytes() == b"previous-valid-archive"
    assert manifest_path.read_text(encoding="utf-8") == '{"rows": 99}\n'
    assert not Path(f"{out_path}.tmp").exists()
    assert not Path(f"{manifest_path}.tmp").exists()


@pytest.mark.integration
@pytest.mark.django_db
def test_export_reports_progress_and_final_count(tmp_path: Path):
    from evaluation.battery.export import export_public_descriptions

    for seq in range(1, 6):
        _create_public_item(seq=seq, description=f"Item {seq}", modality=6)

    messages: list[str] = []
    out_path = tmp_path / "descriptions.jsonl.gz"
    rows = export_public_descriptions(out_path, progress_fn=messages.append, progress_every=2)

    assert rows == 5
    assert any("2" in msg for msg in messages)
    assert any("4" in msg for msg in messages)
    assert "5" in messages[-1]

    cmd_out = io.StringIO()
    out_path_2 = tmp_path / "cmd.jsonl.gz"
    call_command("export_public_descriptions", output=str(out_path_2), stdout=cmd_out)
    assert "5" in cmd_out.getvalue().strip().splitlines()[-1]
