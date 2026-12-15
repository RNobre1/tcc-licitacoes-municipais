"""Semantic index client, collection management, and embedding models for Qdrant."""

import os
from enum import Enum
from typing import Any

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from semantic_index.embedding import (
    EmbeddingModel,
    SentenceTransformerEmbeddingModel,
    collection_name_for_model,
)
from semantic_index.indexing import index_public_items
from semantic_index.search import ScoredPublicItem, StructuredFilter, semantic_search
from semantic_index.system_model import (
    SYSTEM_COLLECTION_STORAGE,
    SYSTEM_EMBEDDING_MODEL,
    SystemCollectionStorageSpec,
    SystemEmbeddingModelSpec,
)

__all__ = [
    "CollectionConfigurationMismatchError",
    "EmbeddingModel",
    "PAYLOAD_INDEX_FIELDS",
    "SYSTEM_COLLECTION_STORAGE",
    "SYSTEM_EMBEDDING_MODEL",
    "ScoredPublicItem",
    "SentenceTransformerEmbeddingModel",
    "StructuredFilter",
    "SystemCollectionStorageSpec",
    "SystemEmbeddingModelSpec",
    "check_health",
    "collection_name_for_model",
    "create_collection",
    "get_qdrant_client",
    "index_public_items",
    "semantic_search",
]

PAYLOAD_INDEX_FIELDS = [
    ("published_on", models.PayloadSchemaType.DATETIME),
    ("state", models.PayloadSchemaType.KEYWORD),
    ("unit", models.PayloadSchemaType.KEYWORD),
    ("item_kind", models.PayloadSchemaType.KEYWORD),
    ("modality", models.PayloadSchemaType.INTEGER),
]


class CollectionConfigurationMismatchError(ValueError):
    """Raised when an existing collection has a different vector or storage configuration."""


def get_qdrant_client(url: str | None = None, timeout: int | None = None) -> QdrantClient:
    """Return a configured QdrantClient instance resolving URL from argument or environment."""
    target_url = url or os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
    return QdrantClient(url=target_url, timeout=timeout, check_compatibility=False)


def check_health(client: Any) -> bool:
    """Check whether Qdrant service is reachable and healthy."""
    try:
        client.get_collections()
        return True
    except Exception:
        return False


def _effective_vector_memory(vectors: Any) -> models.Memory:
    memory = getattr(vectors, "memory", None)
    if memory is not None:
        return memory
    if getattr(vectors, "on_disk", None) is True:
        return models.Memory.COLD
    return models.Memory.CACHED


def _normalized_quantization_config(config: Any) -> Any:
    if config is None:
        return None
    if hasattr(config, "model_dump"):
        return config.model_dump(mode="json", exclude_none=True)
    if isinstance(config, Enum):
        return config.value
    if isinstance(config, dict):
        return {
            key: _normalized_quantization_config(value)
            for key, value in config.items()
            if value is not None
        }
    if hasattr(config, "__dict__"):
        return {
            key: _normalized_quantization_config(value)
            for key, value in vars(config).items()
            if value is not None
        }
    return config


def _assert_matching_configuration(
    client: Any,
    collection_name: str,
    vector_size: int,
    distance: models.Distance,
) -> None:
    info = client.get_collection(collection_name)
    existing_vectors = info.config.params.vectors
    if (existing_vectors.size, existing_vectors.distance) != (vector_size, distance):
        raise CollectionConfigurationMismatchError(
            f"Collection '{collection_name}' exists with configuration "
            f"({existing_vectors.size}, {existing_vectors.distance}), "
            f"conflicting with requested ({vector_size}, {distance})"
        )

    # Enforce A7 storage-mode invariants only on the system model's collection so legacy
    # non-system collections (e.g. E5 created without memory="cold") keep working.
    if collection_name != collection_name_for_model(SYSTEM_EMBEDDING_MODEL):
        return

    expected = SYSTEM_COLLECTION_STORAGE
    existing_memory = _effective_vector_memory(existing_vectors)
    existing_datatype = getattr(existing_vectors, "datatype", None) or models.Datatype.FLOAT32
    existing_quant = getattr(existing_vectors, "quantization_config", None) or getattr(
        info.config, "quantization_config", None
    )
    existing_vec_hnsw = getattr(existing_vectors, "hnsw_config", None)
    info_hnsw = getattr(info.config, "hnsw_config", None)
    hnsw_mismatch = existing_vec_hnsw != expected.hnsw_config
    if expected.hnsw_config is None and info_hnsw is not None:
        hnsw_mismatch = hnsw_mismatch or (
            getattr(info_hnsw, "m", 16),
            getattr(info_hnsw, "ef_construct", 100),
            getattr(info_hnsw, "on_disk", False),
        ) != (16, 100, False)

    quant_mismatch = _normalized_quantization_config(
        existing_quant
    ) != _normalized_quantization_config(expected.quantization_config)

    if (
        existing_memory != expected.memory
        or existing_datatype != expected.datatype
        or quant_mismatch
        or hnsw_mismatch
    ):
        raise CollectionConfigurationMismatchError(
            f"Collection '{collection_name}' exists with storage mode "
            f"(memory={existing_memory}, datatype={existing_datatype}, "
            f"quantization={existing_quant}, hnsw={existing_vec_hnsw}), "
            f"conflicting with requested storage mode "
            f"(memory={expected.memory}, datatype={expected.datatype}, "
            f"quantization={expected.quantization_config}, hnsw={expected.hnsw_config})"
        )


def _ensure_payload_indexes(client: Any, collection_name: str) -> None:
    """Ensure payload indexes exist on filtered fields."""
    if not hasattr(client, "create_payload_index"):
        return
    for field_name, field_schema in PAYLOAD_INDEX_FIELDS:
        try:
            client.create_payload_index(
                collection_name=collection_name,
                field_name=field_name,
                field_schema=field_schema,
            )
        except UnexpectedResponse as exc:
            if exc.status_code == 409 or "already exists" in str(exc).lower():
                continue
            raise


def create_collection(
    client: Any,
    collection_name: str,
    vector_size: int,
    distance: models.Distance,
) -> bool:
    """Create a collection idempotently with A7 storage config and payload indexes."""
    if client.collection_exists(collection_name):
        _assert_matching_configuration(client, collection_name, vector_size, distance)
        _ensure_payload_indexes(client, collection_name)
        return True

    vectors_config = SYSTEM_COLLECTION_STORAGE.vector_params(
        size=vector_size,
        distance=distance,
    )
    try:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=vectors_config,
        )
        _ensure_payload_indexes(client, collection_name)
        return True
    except UnexpectedResponse as exc:
        if exc.status_code == 409:
            _assert_matching_configuration(client, collection_name, vector_size, distance)
            _ensure_payload_indexes(client, collection_name)
            return True
        raise
