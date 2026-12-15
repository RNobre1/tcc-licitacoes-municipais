"""Single source of truth for the system's semantic embedding model."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any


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
