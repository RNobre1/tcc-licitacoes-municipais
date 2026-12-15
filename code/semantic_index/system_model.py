"""Single source of truth for the system's semantic embedding model and collection storage."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from qdrant_client import models


def _freeze_for_hash(value: Any) -> Any:
    if isinstance(value, (dict, MappingProxyType)):
        return tuple(sorted((k, _freeze_for_hash(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_for_hash(v) for v in value)
    if isinstance(value, set):
        return frozenset(_freeze_for_hash(v) for v in value)
    return value


@dataclass(frozen=True)
class SystemEmbeddingModelSpec:
    """Declarative specification for the pinned system embedding model."""

    name: str
    revision: str
    query_prefix: str
    passage_prefix: str
    trust_remote_code: bool
    config_kwargs: MappingProxyType[str, Any]
    max_seq_length: int
    reasons: MappingProxyType[str, str] = field(repr=False)

    def __hash__(self) -> int:
        return hash(
            (
                self.name,
                self.revision,
                self.query_prefix,
                self.passage_prefix,
                self.trust_remote_code,
                _freeze_for_hash(self.config_kwargs),
                self.max_seq_length,
                _freeze_for_hash(self.reasons),
            )
        )

    def sentence_transformer_kwargs(self) -> dict[str, Any]:
        """Return keyword arguments for SentenceTransformerEmbeddingModel."""
        return {
            "model_name": self.name,
            "revision": self.revision,
            "query_prefix": self.query_prefix,
            "passage_prefix": self.passage_prefix,
            "trust_remote_code": self.trust_remote_code,
            "config_kwargs": dict(self.config_kwargs),
            "max_seq_length": self.max_seq_length,
        }


@dataclass(frozen=True)
class SystemCollectionStorageSpec:
    """Declarative Qdrant storage and search parameters for the national collection (A7)."""

    memory: models.Memory
    datatype: models.Datatype
    hnsw_config: models.HnswConfigDiff | None
    quantization_config: models.QuantizationConfig | None
    hnsw_ef: int
    reasons: MappingProxyType[str, str] = field(repr=False)
    rescore: bool = True
    oversampling: float = 3.0

    def __hash__(self) -> int:
        return hash(
            (
                self.memory,
                self.datatype,
                _freeze_for_hash(self.hnsw_config.model_dump() if self.hnsw_config else None),
                _freeze_for_hash(
                    self.quantization_config.model_dump() if self.quantization_config else None
                ),
                self.hnsw_ef,
                self.rescore,
                self.oversampling,
                _freeze_for_hash(self.reasons),
            )
        )

    def vector_params(self, *, size: int, distance: models.Distance) -> models.VectorParams:
        """Return Qdrant VectorParams enforcing the pinned A7 storage mode."""
        return models.VectorParams(
            size=size,
            distance=distance,
            memory=self.memory,
            datatype=self.datatype,
            hnsw_config=self.hnsw_config,
            quantization_config=self.quantization_config,
        )

    def search_params(self, *, exact: bool = False) -> models.SearchParams:
        """Return Qdrant SearchParams using exact FP32 scan or pinned A7 quantization."""
        if exact:
            return models.SearchParams(
                exact=True,
                quantization=models.QuantizationSearchParams(ignore=True),
            )
        return models.SearchParams(
            hnsw_ef=self.hnsw_ef,
            quantization=models.QuantizationSearchParams(
                rescore=self.rescore,
                oversampling=self.oversampling,
            ),
        )


SYSTEM_EMBEDDING_MODEL = SystemEmbeddingModelSpec(
    name="Snowflake/snowflake-arctic-embed-m-v2.0",
    revision="95c2741480856aa9666782eb4afe11959938017f",
    query_prefix="query: ",
    passage_prefix="",
    trust_remote_code=True,
    config_kwargs=MappingProxyType(
        {
            "use_memory_efficient_attention": False,
            "unpad_inputs": False,
        }
    ),
    max_seq_length=8192,
    reasons=MappingProxyType(
        {
            "name": (
                "Selected in decision A2 for higher R1/R2 performance under the 12-month window."
            ),
            "revision": (
                "Pinned commit on Hugging Face Hub for deterministic weights and reproducibility."
            ),
            "query_prefix": (
                "Arctic-embed-m-v2.0 requires the 'query: ' instruction prefix on queries."
            ),
            "passage_prefix": (
                "Battery passage vectors were computed without prefix, so passages stay unprefixed."
            ),
            "trust_remote_code": (
                "Required by the Snowflake Arctic repository for its custom modeling code."
            ),
            "config_kwargs": (
                "Disables xFormers/unpadding so local encodings stay >=0.9999 cosine with the "
                "battery."
            ),
            "max_seq_length": (
                "Uses the full 8192-token context length recorded in the battery manifest."
            ),
        }
    ),
)

SYSTEM_COLLECTION_STORAGE = SystemCollectionStorageSpec(
    memory=models.Memory.COLD,
    datatype=models.Datatype.FLOAT32,
    hnsw_config=None,
    quantization_config=models.BinaryQuantization(
        binary=models.BinaryQuantizationConfig(
            encoding=models.BinaryQuantizationEncoding.ONE_AND_HALF_BITS,
            memory=models.Memory.PINNED,
        )
    ),
    hnsw_ef=200,
    rescore=True,
    oversampling=3.0,
    reasons=MappingProxyType(
        {
            "memory": (
                "Cold on-disk vector placement keeps 16.41M vectors under the 1 GiB RAM budget "
                "(A7)."
            ),
            "datatype": (
                "FP32 preserves full Arctic retrieval quality without precision loss (A7)."
            ),
            "hnsw_config": (
                "Default Qdrant HNSW (m=16, ef_construct=100) met the A7 recall target without "
                "extra build cost."
            ),
            "quantization_config": (
                "15/12 measurement on the national collection adopted 1.5-bit binary quantization "
                "(memory=pinned): Recall@10 0.9957 matched FP32 and fresh-query median latency "
                "dropped from 3.2 s to 43 ms; 2-bit quantization lost with the same latency for "
                "0.8 GiB more memory in a VM that already swaps (A7)."
            ),
            "hnsw_ef": (
                "Query-time hnsw_ef=200 met the A7 recall and latency targets under 12-month "
                "filters."
            ),
            "rescore": (
                "Rescoring top candidates against the on-disk FP32 vectors recovers FP32 Recall@10 "
                "(0.9957 vs 0.9944 without rescore on 15/12) and cuts p95 latency (70 ms vs 213 "
                "ms) (A7)."
            ),
            "oversampling": (
                "Oversampling factor 3.0 pre-selects 3x quantized candidates for FP32 rescoring; "
                "raising it to 5.0 did not improve recall on 15/12 (A7)."
            ),
        }
    ),
)
