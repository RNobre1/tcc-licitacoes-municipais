"""Integration tests for export_public_items_index management command."""

import gzip
import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import numpy as np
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
def test_export_public_items_index_matches_descriptions_and_dtypes(tmp_path: Path):
    item_a = _create_public_item(
        seq=30,
        description="Caneta azul",
        modality=ALLOWED_MODALITIES[0],
        published_on=date(2025, 1, 10),
    )
    item_b = _create_public_item(
        seq=10,
        description="Aço carbono",
        modality=ALLOWED_MODALITIES[1],
        published_on=date(2024, 2, 29),
    )
    item_c = _create_public_item(
        seq=20,
        description="Caneta azul",
        modality=ALLOWED_MODALITIES[2],
        published_on=date(2025, 12, 31),
    )
    # Disallowed modality is excluded; empty descriptions are included with description_index=-1
    _create_public_item(seq=40, description="Ignored modality 5", modality=5)
    empty_1 = _create_public_item(seq=50, description="", modality=6)
    empty_2 = _create_public_item(seq=60, description="", modality=7)

    desc_path = tmp_path / "descriptions.jsonl.gz"
    call_command("export_public_descriptions", output=str(desc_path))
    desc_manifest = json.loads(Path(f"{desc_path}.manifest.json").read_text(encoding="utf-8"))

    with gzip.open(desc_path, "rt", encoding="utf-8") as fh:
        desc_rows = {obj["t"]: obj["i"] for obj in (json.loads(line) for line in fh)}

    items_path = tmp_path / "items.npz"
    out = io.StringIO()
    call_command(
        "export_public_items_index",
        descriptions=str(desc_path),
        output=str(items_path),
        stdout=out,
    )

    assert items_path.is_file()
    manifest_path = Path(f"{items_path}.manifest.json")
    assert manifest_path.is_file()
    assert not Path(f"{items_path}.tmp").exists()
    assert not Path(f"{manifest_path}.tmp").exists()

    with np.load(items_path) as data:
        assert set(data.files) == {"item_id", "description_index", "published_on", "modality"}
        assert data["item_id"].dtype == np.int64
        assert data["description_index"].dtype == np.int32
        assert data["published_on"].dtype == np.int32
        assert data["modality"].dtype == np.int8

        expected_items = sorted([item_a, item_b, item_c, empty_1, empty_2], key=lambda it: it.pk)
        assert data["item_id"].tolist() == [it.pk for it in expected_items]
        assert data["description_index"].tolist() == [
            -1 if it.description == "" else desc_rows[it.description] for it in expected_items
        ]
        epoch = date(1970, 1, 1)
        assert data["published_on"].tolist() == [
            (it.published_on - epoch).days for it in expected_items
        ]
        assert data["modality"].tolist() == [it.modality for it in expected_items]

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["rows"] == 5
    assert manifest["distinct_description_index_count"] == desc_manifest["rows"] == 2
    assert manifest["descriptions_content_sha256"] == desc_manifest["content_sha256"]
    assert manifest["empty_description_count"] == 2
    assert manifest["null_description_count"] == 0
    assert manifest["sample_mismatches"] == 0
    assert manifest["sample_checked"] >= 2


@pytest.mark.integration
@pytest.mark.django_db
def test_export_public_items_index_samples_1000_when_available_and_atomic_on_error(tmp_path: Path):
    # Create 1,050 items with distinct C-order edge cases and duplicate descriptions
    items = [
        PublicItem(
            cnpj="00000000000000",
            year=2025,
            purchase_sequence=idx,
            item_number=1,
            description=f"Item {'A' if idx % 2 == 0 else 'a'} {idx % 1010:04d}",
            unit="UNIDADE",
            unit_normalized="unidade",
            quantity=Decimal("1.0000"),
            estimated_unit_price=Decimal("10.0000"),
            awarded_unit_price=None,
            secret_budget=False,
            published_on=date(2025, 3, 1),
            agency_name="Test Agency",
            agency_cnpj="00000000000000",
            state="PA",
            modality=ALLOWED_MODALITIES[idx % 3],
            item_kind="product",
        )
        for idx in range(1, 1051)
    ]
    PublicItem.objects.bulk_create(items)

    desc_path = tmp_path / "descriptions.jsonl.gz"
    call_command("export_public_descriptions", output=str(desc_path))

    items_path = tmp_path / "items.npz"
    call_command(
        "export_public_items_index",
        descriptions=str(desc_path),
        output=str(items_path),
    )

    manifest = json.loads(Path(f"{items_path}.manifest.json").read_text(encoding="utf-8"))
    assert manifest["rows"] == 1050
    assert manifest["empty_description_count"] == 0
    assert manifest["null_description_count"] == 0
    assert manifest["sample_distinct_indices_checked"] == 1000
    assert manifest["sample_checked"] >= 1000
    assert manifest["sample_mismatches"] == 0

    # Refuses overwrite without --overwrite
    with pytest.raises(CommandError, match="exists"):
        call_command(
            "export_public_items_index",
            descriptions=str(desc_path),
            output=str(items_path),
        )

    # Atomic failure cleans up .tmp and preserves existing files
    old_bytes = items_path.read_bytes()
    with (
        patch("evaluation.battery.export.np.savez", side_effect=RuntimeError("disk full")),
        pytest.raises(RuntimeError, match="disk full"),
    ):
        call_command(
            "export_public_items_index",
            descriptions=str(desc_path),
            output=str(items_path),
            overwrite=True,
        )
    assert items_path.read_bytes() == old_bytes
    assert not Path(f"{items_path}.tmp").exists()
    assert not Path(f"{items_path}.manifest.json.tmp").exists()


@pytest.mark.integration
@pytest.mark.django_db
def test_export_public_items_index_detects_manifest_mismatch_and_null_refusal(tmp_path: Path):
    _create_public_item(seq=1, description="Item 1", modality=6)
    _create_public_item(seq=2, description="Item 2", modality=6)

    desc_path = tmp_path / "descriptions.jsonl.gz"
    call_command("export_public_descriptions", output=str(desc_path))

    items_path = tmp_path / "items.npz"
    with (
        patch("evaluation.battery.export._count_null_descriptions", return_value=1),
        pytest.raises(CommandError, match="NULL"),
    ):
        call_command(
            "export_public_items_index",
            descriptions=str(desc_path),
            output=str(items_path),
        )
    assert not items_path.exists()

    # Add an item after description export so distinct count diverges from manifest
    _create_public_item(seq=3, description="Item 3 added later", modality=6)

    with pytest.raises(CommandError, match="mismatch|rows|distinct"):
        call_command(
            "export_public_items_index",
            descriptions=str(desc_path),
            output=str(items_path),
        )
    assert not items_path.exists()
    assert not Path(f"{items_path}.tmp").exists()
