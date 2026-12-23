import ast
import io
import re
import zoneinfo
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command

_HF_REPO_SHAPE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]+/[A-Za-z0-9][A-Za-z0-9_.-]{2,}$")
_MODEL_TOKEN_RE = re.compile(r"[-_.\d]")
_MIME_PREFIXES = (
    "application/",
    "audio/",
    "font/",
    "image/",
    "multipart/",
    "text/",
    "video/",
)
_ASSET_EXTENSIONS = (
    ".css",
    ".csv",
    ".gz",
    ".htm",
    ".html",
    ".ico",
    ".js",
    ".json",
    ".md",
    ".npy",
    ".npz",
    ".png",
    ".sql",
    ".svg",
    ".txt",
    ".yaml",
    ".yml",
)
_DEMO_CODE_RE = re.compile(r"^DEMO-\d+/\d{4}-\d{2}$")
# Exact PDF/A conformance name passed to WeasyPrint; it is not a Hugging Face repository.
_PDF_CONFORMANCE_NAMES = frozenset({"pdf/a-3u"})
_TIMEZONES = zoneinfo.available_timezones()
_MODEL_VAR_NAMES = {"DEFAULT_MODEL", "MODEL_NAME", "EMBEDDING_MODEL", "SYSTEM_MODEL"}
_MODEL_CALL_NAMES = {
    "SentenceTransformer",
    "SentenceTransformerEmbeddingModel",
    "from_pretrained",
}
_MODEL_KWARG_NAMES = {"model_name", "model", "pretrained_model_name_or_path"}
_EVAL_ONLY_MARKER_RE = re.compile(r"#\s*(?:eval-only|evaluation-only model id):\s*\S+")


def _is_exempt_scan_path(rel_parts: tuple[str, ...]) -> bool:
    dir_parts = rel_parts[:-1]
    if any(part in {".venv", "__pycache__"} for part in dir_parts):
        return True
    if dir_parts and dir_parts[0] in {"tests", "scripts"}:
        return True
    return len(dir_parts) >= 2 and dir_parts[1] in {"tests", "migrations"}


def _is_non_model_slash_literal(value: str) -> bool:
    if value in _TIMEZONES:
        return True
    if value.startswith(_MIME_PREFIXES):
        return True
    if value in _PDF_CONFORMANCE_NAMES:
        return True
    if value.lower().endswith(_ASSET_EXTENSIONS):
        return True
    return bool(_DEMO_CODE_RE.match(value))


def _looks_like_hf_model_id(value: str, *, in_model_context: bool = False) -> bool:
    if not _HF_REPO_SHAPE_RE.match(value):
        return False
    if _is_non_model_slash_literal(value):
        return False
    if in_model_context:
        return True
    return bool(_MODEL_TOKEN_RE.search(value))


def _scan_hardcoded_hf_models(
    code_root: Path,
    *,
    defining_path: Path,
) -> tuple[int, list[str]]:
    """Scan Python modules under code_root for hardcoded Hugging Face model ID strings."""
    resolved_def = defining_path.resolve()
    defining_hits = 0
    violations: list[str] = []

    for py_file in sorted(code_root.rglob("*.py")):
        rel_parts = py_file.relative_to(code_root).parts
        if _is_exempt_scan_path(rel_parts):
            continue

        rel = py_file.relative_to(code_root).as_posix()
        src = py_file.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        tree = ast.parse(src, filename=str(py_file))

        if py_file.resolve() == resolved_def:
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and _looks_like_hf_model_id(node.value, in_model_context=True)
                ):
                    defining_hits += 1
            continue

        context_string_ids: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                if (
                    any(isinstance(t, ast.Name) and t.id in _MODEL_VAR_NAMES for t in node.targets)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    context_string_ids.add(id(node.value))
            elif isinstance(node, ast.AnnAssign):
                if (
                    isinstance(node.target, ast.Name)
                    and node.target.id in _MODEL_VAR_NAMES
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    context_string_ids.add(id(node.value))
            elif isinstance(node, ast.Call):
                func_name = None
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name in _MODEL_CALL_NAMES:
                    if (
                        node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        context_string_ids.add(id(node.args[0]))
                    for kw in node.keywords:
                        if (
                            kw.arg in _MODEL_KWARG_NAMES
                            and isinstance(kw.value, ast.Constant)
                            and isinstance(kw.value.value, str)
                        ):
                            context_string_ids.add(id(kw.value))

        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                in_ctx = id(node) in context_string_ids
                if _looks_like_hf_model_id(node.value, in_model_context=in_ctx):
                    lineno = getattr(node, "lineno", 0)
                    end_lineno = getattr(node, "end_lineno", lineno)
                    if (
                        lineno >= 1
                        and lineno == end_lineno
                        and lineno <= len(src_lines)
                        and _EVAL_ONLY_MARKER_RE.search(src_lines[lineno - 1])
                    ):
                        continue
                    violations.append(f"{rel}:{lineno}: hardcoded HF model id {node.value!r}")

    return defining_hits, violations


def test_system_embedding_model_single_source_of_truth_and_reasons():
    from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

    assert SYSTEM_EMBEDDING_MODEL.name == "Snowflake/snowflake-arctic-embed-m-v2.0"
    assert SYSTEM_EMBEDDING_MODEL.revision == "95c2741480856aa9666782eb4afe11959938017f"
    assert SYSTEM_EMBEDDING_MODEL.query_prefix == "query: "
    assert SYSTEM_EMBEDDING_MODEL.passage_prefix == ""
    assert SYSTEM_EMBEDDING_MODEL.trust_remote_code is True
    assert dict(SYSTEM_EMBEDDING_MODEL.config_kwargs) == {
        "use_memory_efficient_attention": False,
        "unpad_inputs": False,
    }
    assert SYSTEM_EMBEDDING_MODEL.max_seq_length == 8192

    required_fields = (
        "name",
        "revision",
        "query_prefix",
        "passage_prefix",
        "trust_remote_code",
        "config_kwargs",
        "max_seq_length",
    )
    assert set(SYSTEM_EMBEDDING_MODEL.reasons.keys()) == set(required_fields)
    for field_name in required_fields:
        reason = SYSTEM_EMBEDDING_MODEL.reasons[field_name]
        assert isinstance(reason, str) and reason.strip()


def test_system_embedding_model_spec_is_hashable_and_has_single_reason_source():
    from dataclasses import replace

    from semantic_index import system_model
    from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

    assert isinstance(hash(SYSTEM_EMBEDDING_MODEL), int)
    assert {SYSTEM_EMBEDDING_MODEL: "ok"}[SYSTEM_EMBEDDING_MODEL] == "ok"

    clone = replace(SYSTEM_EMBEDDING_MODEL)
    assert clone == SYSTEM_EMBEDDING_MODEL
    assert hash(clone) == hash(SYSTEM_EMBEDDING_MODEL)

    source = Path(system_model.__file__).read_text(encoding="utf-8")
    assert "# Why:" not in source


def test_system_collection_storage_single_source_of_truth_and_reasons():
    from dataclasses import replace

    from qdrant_client import models

    from semantic_index.system_model import SYSTEM_COLLECTION_STORAGE

    expected_quant = models.BinaryQuantization(
        binary=models.BinaryQuantizationConfig(
            encoding=models.BinaryQuantizationEncoding.ONE_AND_HALF_BITS,
            memory=models.Memory.PINNED,
        )
    )
    assert SYSTEM_COLLECTION_STORAGE.memory == models.Memory.COLD
    assert SYSTEM_COLLECTION_STORAGE.datatype == models.Datatype.FLOAT32
    assert SYSTEM_COLLECTION_STORAGE.hnsw_config is None
    assert SYSTEM_COLLECTION_STORAGE.quantization_config == expected_quant
    assert SYSTEM_COLLECTION_STORAGE.quantization_config.binary.always_ram is None
    assert SYSTEM_COLLECTION_STORAGE.quantization_config.model_dump(exclude_none=True) == {
        "binary": {"encoding": "one_and_half_bits", "memory": "pinned"}
    }
    assert SYSTEM_COLLECTION_STORAGE.hnsw_ef == 200
    assert SYSTEM_COLLECTION_STORAGE.rescore is True
    assert SYSTEM_COLLECTION_STORAGE.oversampling == 3.0

    required_fields = (
        "memory",
        "datatype",
        "hnsw_config",
        "quantization_config",
        "hnsw_ef",
        "rescore",
        "oversampling",
    )
    assert set(SYSTEM_COLLECTION_STORAGE.reasons.keys()) == set(required_fields)
    for field_name in required_fields:
        reason = SYSTEM_COLLECTION_STORAGE.reasons[field_name]
        assert isinstance(reason, str) and reason.strip()

    quant_reason = SYSTEM_COLLECTION_STORAGE.reasons["quantization_config"]
    assert "15/12" in quant_reason
    assert "0.9957" in quant_reason
    assert "43 ms" in quant_reason
    assert "3.2 s" in quant_reason
    assert "0.8 GiB" in quant_reason
    assert "swap" in quant_reason

    assert isinstance(hash(SYSTEM_COLLECTION_STORAGE), int)
    assert replace(SYSTEM_COLLECTION_STORAGE) == SYSTEM_COLLECTION_STORAGE
    assert hash(replace(SYSTEM_COLLECTION_STORAGE, rescore=False)) != hash(
        SYSTEM_COLLECTION_STORAGE
    )
    assert hash(replace(SYSTEM_COLLECTION_STORAGE, oversampling=5.0)) != hash(
        SYSTEM_COLLECTION_STORAGE
    )

    vp = SYSTEM_COLLECTION_STORAGE.vector_params(size=768, distance=models.Distance.COSINE)
    assert vp.size == 768
    assert vp.distance == models.Distance.COSINE
    assert vp.memory == models.Memory.COLD
    assert vp.datatype == models.Datatype.FLOAT32
    assert vp.hnsw_config is None
    assert vp.quantization_config == expected_quant

    assert SYSTEM_COLLECTION_STORAGE.search_params() == models.SearchParams(
        hnsw_ef=200,
        quantization=models.QuantizationSearchParams(
            rescore=True,
            oversampling=3.0,
        ),
    )
    assert SYSTEM_COLLECTION_STORAGE.search_params(exact=True) == models.SearchParams(
        exact=True,
        quantization=models.QuantizationSearchParams(ignore=True),
    )
    custom_spec = replace(
        SYSTEM_COLLECTION_STORAGE,
        hnsw_ef=128,
        rescore=False,
        oversampling=5.0,
    )
    assert custom_spec.search_params() == models.SearchParams(
        hnsw_ef=128,
        quantization=models.QuantizationSearchParams(
            rescore=False,
            oversampling=5.0,
        ),
    )
    assert custom_spec.search_params(exact=True) == models.SearchParams(
        exact=True,
        quantization=models.QuantizationSearchParams(ignore=True),
    )


def test_views_and_commands_derive_model_defaults_from_single_source():
    from pricing import views
    from semantic_index.management.commands import index_public_items, prune_index
    from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

    expected_name = SYSTEM_EMBEDDING_MODEL.name
    expected_revision = SYSTEM_EMBEDDING_MODEL.revision

    assert expected_name == views.DEFAULT_MODEL
    assert expected_revision == views.DEFAULT_REVISION
    assert expected_name == index_public_items.DEFAULT_MODEL
    assert expected_revision == index_public_items.DEFAULT_REVISION
    assert expected_name == prune_index.DEFAULT_MODEL
    assert expected_revision == prune_index.DEFAULT_REVISION


def test_get_embedding_model_passes_full_system_model_spec(monkeypatch):
    from pricing import views
    from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

    monkeypatch.setattr(views, "_EMBEDDING_MODEL", None)
    mock_cls = MagicMock()
    monkeypatch.setattr("semantic_index.embedding.SentenceTransformerEmbeddingModel", mock_cls)

    views.get_embedding_model()

    mock_cls.assert_called_once_with(**SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs())


@pytest.mark.django_db
def test_index_public_items_command_default_passes_full_system_model_spec():
    from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

    fake_model = SimpleNamespace(
        name=SYSTEM_EMBEDDING_MODEL.name,
        revision=SYSTEM_EMBEDDING_MODEL.revision,
        dimension=768,
    )
    mock_client = MagicMock()
    mock_client.collection_exists.return_value = False
    out = io.StringIO()

    with (
        patch(
            "semantic_index.management.commands.index_public_items.SentenceTransformerEmbeddingModel",
            autospec=True,
            return_value=fake_model,
        ) as mock_cls,
        patch("semantic_index.get_qdrant_client", return_value=mock_client),
    ):
        call_command("index_public_items", stdout=out)

    mock_cls.assert_called_once_with(**SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs())


@pytest.mark.django_db
def test_index_public_items_command_derives_kwargs_including_new_spec_fields(monkeypatch):
    from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL, SystemEmbeddingModelSpec

    extended_kwargs = {
        **SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs(),
        "extra_spec_field": "sentinel",
    }
    monkeypatch.setattr(
        SystemEmbeddingModelSpec,
        "sentence_transformer_kwargs",
        lambda self: dict(extended_kwargs),
    )

    fake_model = SimpleNamespace(
        name=SYSTEM_EMBEDDING_MODEL.name,
        revision="custom-rev-123",
        dimension=768,
    )
    mock_client = MagicMock()
    mock_client.collection_exists.return_value = False
    out = io.StringIO()

    with (
        patch(
            "semantic_index.management.commands.index_public_items.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ) as mock_cls,
        patch("semantic_index.get_qdrant_client", return_value=mock_client),
    ):
        call_command("index_public_items", revision="custom-rev-123", stdout=out)

    mock_cls.assert_called_once_with(**{**extended_kwargs, "revision": "custom-rev-123"})


def test_arctic_battery_vector_test_skips_with_clear_reason_when_files_absent(
    monkeypatch, tmp_path: Path
):
    from tests.integration import test_arctic_battery_vectors as mod

    monkeypatch.setattr(mod, "QUERIES_PATH", tmp_path / "missing_queries.jsonl.gz")
    monkeypatch.setattr(mod, "ARCTIC_VECTORS_DIR", tmp_path / "missing_arctic")

    with pytest.raises(pytest.skip.Exception, match="Recorded Arctic battery files are absent"):
        mod.test_arctic_system_model_matches_recorded_battery_query_vectors(monkeypatch)


def test_no_hardcoded_hf_model_ids_outside_single_source_of_truth(tmp_path: Path):
    from semantic_index import system_model

    code_root = Path(__file__).resolve().parent.parent
    defining_path = Path(system_model.__file__).resolve()

    defining_hits, violations = _scan_hardcoded_hf_models(code_root, defining_path=defining_path)
    assert defining_hits == 1
    assert violations == [], (
        "Found hardcoded Hugging Face model IDs outside semantic_index/system_model.py:\n"
        + "\n".join(violations)
    )

    # Probe test: catches violations in modules, evaluation/battery/, and nested app scripts/
    # while exempting top-level tests/, top-level scripts/, package test/migration dirs,
    # and lines carrying `# eval-only: <reason>`.
    fake_code = tmp_path / "fake_code"
    (fake_code / "semantic_index").mkdir(parents=True)
    (fake_code / "pricing" / "tests").mkdir(parents=True)
    (fake_code / "pricing" / "sub" / "migrations").mkdir(parents=True)
    (fake_code / "ingestion" / "migrations").mkdir(parents=True)
    (fake_code / "ingestion" / "scripts").mkdir(parents=True)
    (fake_code / "evaluation" / "battery").mkdir(parents=True)
    (fake_code / "tests").mkdir(parents=True)
    (fake_code / "scripts").mkdir(parents=True)

    fake_def = fake_code / "semantic_index" / "system_model.py"
    fake_def.write_text('NAME = "Snowflake/snowflake-arctic-embed-m-v2.0"\n', encoding="utf-8")
    (fake_code / "pricing" / "dup.py").write_text(
        'DEFAULT_MODEL = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "pricing" / "plain_call.py").write_text(
        'SentenceTransformer("customorg/plainmodel")\n', encoding="utf-8"
    )
    (fake_code / "pricing" / "tests.py").write_text(
        'DEFAULT_MODEL = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "pricing" / "sub" / "migrations" / "sneaky.py").write_text(
        'DEFAULT_MODEL = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "pricing" / "clean.py").write_text(
        'MIME = "application/json"\nTPL = "pricing/screening.html"\nTZ = "America/Sao_Paulo"\n',
        encoding="utf-8",
    )
    (fake_code / "pricing" / "tests" / "helper.py").write_text(
        'M = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "ingestion" / "migrations" / "0001_initial.py").write_text(
        'M = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "ingestion" / "scripts" / "local_bench.py").write_text(
        'M = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "evaluation" / "battery" / "new_probe.py").write_text(
        'M = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "evaluation" / "battery" / "marked.py").write_text(
        (
            'LEN_MODEL = "PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir"'
            "  # eval-only: R1\n"
            'MISSING_REASON = "org/model-without-reason"  # eval-only:\n'
        ),
        encoding="utf-8",
    )
    (fake_code / "tests" / "test_ok.py").write_text(
        'M = "intfloat/multilingual-e5-base"\n', encoding="utf-8"
    )
    (fake_code / "scripts" / "bench.py").write_text(
        'M = "Snowflake/snowflake-arctic-embed-m-v2.0"\n', encoding="utf-8"
    )

    fake_hits, fake_violations = _scan_hardcoded_hf_models(fake_code, defining_path=fake_def)
    assert fake_hits == 1
    assert any(v.startswith("pricing/dup.py:") for v in fake_violations)
    assert any(v.startswith("pricing/plain_call.py:") for v in fake_violations)
    assert any(v.startswith("pricing/tests.py:") for v in fake_violations)
    assert any(v.startswith("pricing/sub/migrations/sneaky.py:") for v in fake_violations)
    assert any(v.startswith("ingestion/scripts/local_bench.py:") for v in fake_violations)
    assert any(v.startswith("evaluation/battery/new_probe.py:") for v in fake_violations)
    assert any(v.startswith("evaluation/battery/marked.py:2:") for v in fake_violations)
    assert not any(v.startswith("evaluation/battery/marked.py:1:") for v in fake_violations)
    assert not any(v.startswith("pricing/clean.py:") for v in fake_violations)
    assert not any(v.startswith("pricing/tests/") for v in fake_violations)
    assert not any(v.startswith("ingestion/migrations/") for v in fake_violations)
    assert not any(v.startswith("tests/") for v in fake_violations)
    assert not any(v.startswith("scripts/") for v in fake_violations)
