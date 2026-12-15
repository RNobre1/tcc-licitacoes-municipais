from __future__ import annotations

import contextlib
import io
import uuid
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from qdrant_client import models

from semantic_index import get_qdrant_client
from semantic_index.indexing import build_public_item_payload
from tests.test_load_battery_vectors import (
    DeterministicArcticFakeModel,
    _build_tiny_battery,
    _deterministic_embed,
)


@pytest.mark.integration
@pytest.mark.django_db
def test_load_battery_vectors_end_to_end_on_live_qdrant(tmp_path: Path):
    """Integration: loads fake battery + non-battery items to a unique live Qdrant collection."""
    data = _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    items = data["items"]
    desc_to_idx = data["desc_to_idx"]
    all_vecs = data["all_vecs"]
    empty_vec = data["empty_vec"]

    client = get_qdrant_client()
    collection_name = f"test_a7_loader_{uuid.uuid4().hex[:8]}"
    fake_model = DeterministicArcticFakeModel(dimension=16)
    out = io.StringIO()

    try:
        with (
            patch(
                "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
                return_value=fake_model,
            ),
            patch("semantic_index.get_qdrant_client", return_value=client),
        ):
            call_command(
                "load_battery_vectors",
                battery_dir=str(tmp_path),
                collection=collection_name,
                batch_size=3,
                stdout=out,
            )

        assert client.collection_exists(collection_name)
        info = client.get_collection(collection_name)
        assert info.points_count == len(items)
        assert info.config.params.vectors.memory == models.Memory.COLD
        assert info.config.params.vectors.datatype == models.Datatype.FLOAT32

        records = client.retrieve(
            collection_name=collection_name,
            ids=[it.pk for it in items],
            with_payload=True,
            with_vectors=True,
        )
        by_id = {int(rec.id): rec for rec in records}
        assert set(by_id.keys()) == {it.pk for it in items}

        for item in items:
            rec = by_id[item.pk]
            assert rec.payload == build_public_item_payload(item)
            if item.modality in (6, 7, 8):
                expected = (
                    empty_vec if item.description == "" else all_vecs[desc_to_idx[item.description]]
                )
            else:
                expected = _deterministic_embed([item.description], dim=16)[0]
            np.testing.assert_allclose(rec.vector, expected, atol=1e-6)

        # Standalone --verify-only must succeed on live Qdrant without loading anything
        verify_out = io.StringIO()
        with (
            patch(
                "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
                return_value=fake_model,
            ),
            patch("semantic_index.get_qdrant_client", return_value=client),
        ):
            call_command(
                "load_battery_vectors",
                battery_dir=str(tmp_path),
                collection=collection_name,
                verify_only=True,
                stdout=verify_out,
            )
        assert "Post-load verification passed (9/9 points" in verify_out.getvalue()

        # Deleting 1 point must fail --verify-only exact count check
        client.delete(
            collection_name=collection_name,
            points_selector=models.PointIdsList(points=[items[0].pk]),
            wait=True,
        )
        with (
            patch(
                "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
                return_value=fake_model,
            ),
            patch("semantic_index.get_qdrant_client", return_value=client),
            pytest.raises(CommandError, match="exact count mismatch"),
        ):
            call_command(
                "load_battery_vectors",
                battery_dir=str(tmp_path),
                collection=collection_name,
                verify_only=True,
                stdout=io.StringIO(),
            )
    finally:
        with contextlib.suppress(Exception):
            if client.collection_exists(collection_name):
                client.delete_collection(collection_name)
        client.close()
