import contextlib
import uuid
from types import SimpleNamespace

import httpx
import pytest
from qdrant_client import models

import semantic_index
from semantic_index import (
    CollectionConfigurationMismatchError,
    check_health,
    collection_name_for_model,
    create_collection,
    get_qdrant_client,
)


@pytest.fixture
def live_qdrant_client():
    """Fixture providing a connected Qdrant client or failing with a clear make up hint."""
    client = get_qdrant_client()
    failure = None
    try:
        client.get_collections()
    except Exception as exc:
        failure = str(exc)

    if failure:
        client.close()
        pytest.fail(
            f"Could not connect to Qdrant: {failure}\nStart the services with 'make up' in code/.",
            pytrace=False,
        )

    try:
        yield client
    finally:
        client.close()


@pytest.mark.integration
class TestQdrantIntegration:
    """Integration tests verifying connectivity and collection management on live Qdrant."""

    def test_qdrant_health_check(self, live_qdrant_client):
        """Integration: verifies check_health reports True against the running Qdrant instance."""
        assert check_health(live_qdrant_client) is True

    def test_create_collection_idempotent_with_explicit_vector_params(self, live_qdrant_client):
        """Integration: creates collection twice with non-default vector params."""
        collection_name = f"test_semantic_index_{uuid.uuid4().hex[:8]}"
        try:
            res1 = create_collection(
                live_qdrant_client,
                collection_name=collection_name,
                vector_size=384,
                distance=models.Distance.EUCLID,
            )
            assert res1 is True

            # Second call with identical arguments must succeed with identical result
            res2 = create_collection(
                live_qdrant_client,
                collection_name=collection_name,
                vector_size=384,
                distance=models.Distance.EUCLID,
            )
            assert res2 is True

            assert live_qdrant_client.collection_exists(collection_name)
            info = live_qdrant_client.get_collection(collection_name)
            assert info.config.params.vectors.size == 384
            assert info.config.params.vectors.distance == models.Distance.EUCLID
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_applies_cold_fp32_storage_mode_on_live_qdrant(
        self, live_qdrant_client
    ):
        """Integration: reads back memory=cold, FP32, default HNSW, and 1.5-bit pinned binary."""
        collection_name = f"test_a7_storage_{uuid.uuid4().hex[:8]}"
        try:
            assert (
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=16,
                    distance=models.Distance.COSINE,
                )
                is True
            )

            info = live_qdrant_client.get_collection(collection_name)
            assert info.config.params.vectors.memory == models.Memory.COLD
            assert info.config.params.vectors.datatype == models.Datatype.FLOAT32
            assert info.config.hnsw_config.m == 16
            assert info.config.hnsw_config.ef_construct == 100
            assert info.config.hnsw_config.on_disk is False
            assert info.config.quantization_config is None
            vec_quant = info.config.params.vectors.quantization_config
            assert isinstance(vec_quant, models.BinaryQuantization)
            assert vec_quant.binary.encoding == models.BinaryQuantizationEncoding.ONE_AND_HALF_BITS
            assert vec_quant.binary.memory == models.Memory.PINNED

            rest_uri = str(live_qdrant_client._client.rest_uri).rstrip("/")
            rest_resp = httpx.get(f"{rest_uri}/collections/{collection_name}", timeout=10.0)
            rest_resp.raise_for_status()
            rest_config = rest_resp.json()["result"]["config"]
            assert rest_config["params"]["vectors"]["memory"] == "cold"
            assert rest_config["params"]["vectors"]["datatype"] == "float32"
            assert rest_config["params"]["vectors"]["quantization_config"] == {
                "binary": {"encoding": "one_and_half_bits", "memory": "pinned"}
            }
            assert rest_config["quantization_config"] is None
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_vector_level_quantization_passes_guard_on_live_qdrant(
        self, live_qdrant_client, monkeypatch
    ):
        """Integration: vector-level 1.5-bit pinned creation reads back and passes guard."""
        fake_sys_model = SimpleNamespace(name="test-a7-vector", revision=uuid.uuid4().hex[:8])
        collection_name = f"test_a7_vector_{uuid.uuid4().hex[:8]}"
        monkeypatch.setattr(semantic_index, "SYSTEM_EMBEDDING_MODEL", fake_sys_model)
        monkeypatch.setattr(semantic_index, "collection_name_for_model", lambda _m: collection_name)
        try:
            assert (
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=16,
                    distance=models.Distance.COSINE,
                )
                is True
            )

            info = live_qdrant_client.get_collection(collection_name)
            vec_quant = info.config.params.vectors.quantization_config
            assert isinstance(vec_quant, models.BinaryQuantization)
            assert vec_quant.binary.encoding == models.BinaryQuantizationEncoding.ONE_AND_HALF_BITS
            assert vec_quant.binary.memory == models.Memory.PINNED

            assert (
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=16,
                    distance=models.Distance.COSINE,
                )
                is True
            )
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_collection_level_patch_passes_guard_on_live_qdrant(
        self, live_qdrant_client, monkeypatch
    ):
        """Integration: collection-level PATCH of 1.5-bit pinned quantization passes guard."""
        fake_sys_model = SimpleNamespace(name="test-a7-patch", revision=uuid.uuid4().hex[:8])
        collection_name = f"test_a7_patch_{uuid.uuid4().hex[:8]}"
        monkeypatch.setattr(semantic_index, "SYSTEM_EMBEDDING_MODEL", fake_sys_model)
        monkeypatch.setattr(semantic_index, "collection_name_for_model", lambda _m: collection_name)
        try:
            live_qdrant_client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=16,
                    distance=models.Distance.COSINE,
                    memory=models.Memory.COLD,
                    datatype=models.Datatype.FLOAT32,
                ),
            )
            rest_uri = str(live_qdrant_client._client.rest_uri).rstrip("/")
            patch_resp = httpx.patch(
                f"{rest_uri}/collections/{collection_name}",
                json={
                    "quantization_config": {
                        "binary": {
                            "encoding": "one_and_half_bits",
                            "memory": "pinned",
                        }
                    }
                },
                timeout=10.0,
            )
            patch_resp.raise_for_status()

            info = live_qdrant_client.get_collection(collection_name)
            assert info.config.params.vectors.quantization_config is None
            coll_quant = info.config.quantization_config
            assert isinstance(coll_quant, models.BinaryQuantization)
            assert coll_quant.binary.encoding == models.BinaryQuantizationEncoding.ONE_AND_HALF_BITS
            assert coll_quant.binary.memory == models.Memory.PINNED

            assert (
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=16,
                    distance=models.Distance.COSINE,
                )
                is True
            )
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_rejects_two_bits_quantization_on_live_qdrant(
        self, live_qdrant_client, monkeypatch
    ):
        """Integration: system collection with 2-bit binary quantization raises mismatch."""
        fake_sys_model = SimpleNamespace(name="test-a7-two-bits", revision=uuid.uuid4().hex[:8])
        collection_name = f"test_a7_two_bits_{uuid.uuid4().hex[:8]}"
        monkeypatch.setattr(semantic_index, "SYSTEM_EMBEDDING_MODEL", fake_sys_model)
        monkeypatch.setattr(semantic_index, "collection_name_for_model", lambda _m: collection_name)
        try:
            live_qdrant_client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=16,
                    distance=models.Distance.COSINE,
                    memory=models.Memory.COLD,
                    datatype=models.Datatype.FLOAT32,
                    quantization_config=models.BinaryQuantization(
                        binary=models.BinaryQuantizationConfig(
                            encoding=models.BinaryQuantizationEncoding.TWO_BITS,
                            memory=models.Memory.PINNED,
                        )
                    ),
                ),
            )
            with pytest.raises(CollectionConfigurationMismatchError, match="storage"):
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=16,
                    distance=models.Distance.COSINE,
                )
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_with_conflicting_storage_mode_raises_on_live_qdrant(
        self, live_qdrant_client, monkeypatch
    ):
        """Integration: system collection created cached conflicts with cold FP32 storage mode."""
        fake_sys_model = SimpleNamespace(name="test-a7-conflict", revision=uuid.uuid4().hex[:8])
        monkeypatch.setattr(semantic_index, "SYSTEM_EMBEDDING_MODEL", fake_sys_model)
        collection_name = collection_name_for_model(fake_sys_model)
        try:
            live_qdrant_client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=16,
                    distance=models.Distance.COSINE,
                    memory=models.Memory.CACHED,
                ),
            )
            with pytest.raises(CollectionConfigurationMismatchError, match="storage"):
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=16,
                    distance=models.Distance.COSINE,
                )
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_tolerates_legacy_collection_without_memory_on_live_qdrant(
        self, live_qdrant_client
    ):
        """Integration: legacy non-system collection (size+distance, no memory) still succeeds."""
        collection_name = f"items_intfloat_multilingual_e5_base_legacy_{uuid.uuid4().hex[:8]}"
        try:
            live_qdrant_client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=16,
                    distance=models.Distance.COSINE,
                ),
            )
            assert (
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=16,
                    distance=models.Distance.COSINE,
                )
                is True
            )
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_creates_payload_indexes(self, live_qdrant_client):
        """Integration: verifies payload indexes are created on filtered fields."""
        collection_name = f"test_payload_idx_{uuid.uuid4().hex[:8]}"
        try:
            create_collection(
                live_qdrant_client,
                collection_name=collection_name,
                vector_size=16,
                distance=models.Distance.COSINE,
            )
            info = live_qdrant_client.get_collection(collection_name)
            schema = info.payload_schema
            assert "published_on" in schema
            assert schema["published_on"].data_type == models.PayloadSchemaType.DATETIME
            assert "state" in schema
            assert schema["state"].data_type == models.PayloadSchemaType.KEYWORD
            assert "unit" in schema
            assert schema["unit"].data_type == models.PayloadSchemaType.KEYWORD
            assert "item_kind" in schema
            assert schema["item_kind"].data_type == models.PayloadSchemaType.KEYWORD
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_create_collection_with_different_configuration_raises_error(self, live_qdrant_client):
        """Integration: creating collection with conflicting configuration raises error."""
        collection_name = f"test_semantic_index_{uuid.uuid4().hex[:8]}"
        try:
            create_collection(
                live_qdrant_client,
                collection_name=collection_name,
                vector_size=384,
                distance=models.Distance.EUCLID,
            )
            with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
                create_collection(
                    live_qdrant_client,
                    collection_name=collection_name,
                    vector_size=512,
                    distance=models.Distance.COSINE,
                )
            msg = str(exc_info.value)
            assert collection_name in msg
            assert "384" in msg and str(models.Distance.EUCLID) in msg
            assert "512" in msg and str(models.Distance.COSINE) in msg

            info = live_qdrant_client.get_collection(collection_name)
            assert info.config.params.vectors.size == 384
            assert info.config.params.vectors.distance == models.Distance.EUCLID
        finally:
            with contextlib.suppress(Exception):
                live_qdrant_client.delete_collection(collection_name)

    def test_service_down_clean_failure_handling(self):
        """Integration: verifies unreachable Qdrant raises connection error for clean reporting."""
        client = get_qdrant_client(url="http://127.0.0.1:59999")
        try:
            # Test check_health directly against unreachable host without prior client.close()
            assert check_health(client) is False

            failure = None
            try:
                client.get_collections()
            except Exception as exc:
                failure = str(exc)

            assert failure is not None
            assert "connection" in failure.lower() or "refused" in failure.lower()
        finally:
            client.close()
