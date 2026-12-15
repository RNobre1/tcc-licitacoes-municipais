import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

_E5_MODEL_RE = re.compile(r"(^|/)(multilingual-)?e5-(small|base|large)(-v2)?$", re.IGNORECASE)


@runtime_checkable
class EmbeddingModel(Protocol):
    """Protocol for embedding models used in semantic search."""

    name: str
    revision: str
    dimension: int

    def embed_queries(self, queries: Sequence[str]) -> list[list[float]]:
        """Embed search queries into vectors."""
        ...

    def embed_passages(self, passages: Sequence[str]) -> list[list[float]]:
        """Embed item passages/descriptions into vectors."""
        ...


class SentenceTransformerEmbeddingModel:
    """Embedding model backed by sentence-transformers with pinned revision and prefixes."""

    def __init__(
        self,
        model_name: str,
        revision: str,
        query_prefix: str | None = None,
        passage_prefix: str | None = None,
        trust_remote_code: bool | None = None,
        config_kwargs: Mapping[str, Any] | None = None,
        max_seq_length: int | None = None,
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self._model_name = model_name
        self._revision = revision

        st_kwargs: dict[str, Any] = {"revision": revision}
        if trust_remote_code is not None:
            st_kwargs["trust_remote_code"] = trust_remote_code
        if config_kwargs is not None:
            st_kwargs["config_kwargs"] = dict(config_kwargs)

        self._st_model = SentenceTransformer(model_name, **st_kwargs)
        if max_seq_length is not None:
            self._st_model.max_seq_length = max_seq_length

        # Default prefixes apply only to the E5 family; system models pass explicit prefixes
        # and other models default to empty prefixes.
        is_e5_family = bool(_E5_MODEL_RE.search(model_name))
        self._query_prefix = (
            query_prefix if query_prefix is not None else ("query: " if is_e5_family else "")
        )
        self._passage_prefix = (
            passage_prefix if passage_prefix is not None else ("passage: " if is_e5_family else "")
        )

    @property
    def name(self) -> str:
        return self._model_name

    @property
    def revision(self) -> str:
        return self._revision

    @property
    def dimension(self) -> int:
        dim = getattr(self._st_model, "get_sentence_embedding_dimension", None)
        if callable(dim):
            return int(dim())
        return 768

    def embed_queries(self, queries: Sequence[str]) -> list[list[float]]:
        prefixed = [f"{self._query_prefix}{q}" for q in queries]
        embeddings = self._st_model.encode(prefixed, normalize_embeddings=True)
        if hasattr(embeddings, "tolist"):
            return embeddings.tolist()
        return [list(vec) for vec in embeddings]

    def embed_passages(self, passages: Sequence[str]) -> list[list[float]]:
        prefixed = [f"{self._passage_prefix}{p}" for p in passages]
        embeddings = self._st_model.encode(prefixed, normalize_embeddings=True)
        if hasattr(embeddings, "tolist"):
            return embeddings.tolist()
        return [list(vec) for vec in embeddings]


def collection_name_for_model(model: EmbeddingModel) -> str:
    """Return a unique, clean Qdrant collection name for a model and revision."""
    clean_name = re.sub(r"[^a-zA-Z0-9]+", "_", model.name).strip("_").lower()
    clean_rev = re.sub(r"[^a-zA-Z0-9]+", "_", model.revision).strip("_").lower()
    return f"items_{clean_name}_{clean_rev}"
