from collections.abc import Iterable, Sequence
from typing import Any

from django.db.models import Q
from qdrant_client import models

from ingestion.units import normalize_unit
from semantic_index.embedding import EmbeddingModel, collection_name_for_model


def is_unit_unnormalized(item: Any) -> bool:
    """Return True when an item has a non-blank unit with a blank unit_normalized."""
    return bool(
        not normalize_unit(getattr(item, "unit_normalized", ""))
        and normalize_unit(getattr(item, "unit", ""))
    )


def validate_normalized_units(items: Iterable[Any]) -> None:
    """Refuse items that carry a non-blank unit without a normalized unit."""
    unnormalized_count = sum(1 for it in items if is_unit_unnormalized(it))
    if unnormalized_count:
        raise ValueError(
            f"Refusing to index {unnormalized_count} item(s) with non-blank unit "
            "and blank unit_normalized"
        )


def build_public_item_payload(item: Any) -> dict[str, Any]:
    """Build the Qdrant payload dictionary for a PublicItem, enforcing unit normalization."""
    if is_unit_unnormalized(item):
        raise ValueError(
            "Refusing to index 1 item(s) with non-blank unit and blank unit_normalized"
        )

    normalized_unit = getattr(item, "unit_normalized", "") or ""
    pub_date = getattr(item, "published_on", None)
    if hasattr(pub_date, "isoformat"):
        pub_date_str = pub_date.isoformat()
    elif pub_date:
        pub_date_str = str(pub_date)[:10]
    else:
        pub_date_str = ""

    return {
        "unit": normalized_unit,
        "state": getattr(item, "state", ""),
        "published_on": pub_date_str,
        "item_kind": getattr(item, "item_kind", ""),
        "modality": int(getattr(item, "modality", 0) or 0),
    }


def index_public_items(
    model: EmbeddingModel,
    items: Sequence[Any] | Iterable[Any],
    client: Any = None,
    batch_size: int = 256,
) -> int:
    """Index public items into a Qdrant collection named for the given model and revision."""
    if (
        hasattr(items, "filter")
        and hasattr(items, "query")
        and not getattr(items.query, "is_sliced", False)
    ):
        unnormalized_count = sum(
            1
            for raw_value in items.filter(
                Q(unit_normalized="") | Q(unit_normalized__regex=r"^\s*$")
            )
            .exclude(unit="")
            .values_list("unit", flat=True)
            .iterator(chunk_size=2000)
            if normalize_unit(raw_value)
        )
        if unnormalized_count:
            raise ValueError(
                f"Refusing to index {unnormalized_count} item(s) with non-blank unit "
                "and blank unit_normalized"
            )
    elif isinstance(items, Sequence):
        validate_normalized_units(items)

    iterator = items.iterator(chunk_size=batch_size) if hasattr(items, "iterator") else iter(items)
    try:
        try:
            first_item = next(iterator)
        except StopIteration:
            return 0

        from semantic_index import create_collection, get_qdrant_client

        qdrant_client = client if client is not None else get_qdrant_client()
        collection_name = collection_name_for_model(model)

        create_collection(
            client=qdrant_client,
            collection_name=collection_name,
            vector_size=model.dimension,
            distance=models.Distance.COSINE,
        )

        total_indexed = 0
        batch = [first_item]

        def _flush_batch(current_batch: list[Any]) -> int:
            validate_normalized_units(current_batch)
            descriptions = [getattr(it, "description", "") for it in current_batch]
            vectors = model.embed_passages(descriptions)

            points = [
                models.PointStruct(
                    id=int(it.pk),
                    vector=vec,
                    payload=build_public_item_payload(it),
                )
                for it, vec in zip(current_batch, vectors, strict=True)
            ]

            qdrant_client.upsert(
                collection_name=collection_name,
                points=points,
            )
            return len(points)

        for it in iterator:
            batch.append(it)
            if len(batch) >= batch_size:
                total_indexed += _flush_batch(batch)
                batch.clear()

        if batch:
            total_indexed += _flush_batch(batch)
            batch.clear()

        return total_indexed
    finally:
        close_iter = getattr(iterator, "close", None)
        if close_iter is not None:
            close_iter()
