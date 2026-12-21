"""Daily incremental fetch, PublicItem build, and Qdrant index update (A3)."""

from __future__ import annotations

import concurrent.futures
import functools
import json
import math
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

import semantic_index
from ingestion.builder import PUB_ENDPOINT, build_public_items
from ingestion.client import (
    DEFAULT_PNCP_BASE_URL,
    PncpResponseError,
    TransportCallable,
    fetch_items,
    fetch_publications,
    urllib_transport,
)
from ingestion.management.commands.fetch_pncp import (
    PNCP_TIMEZONE,
    create_retrying_transport,
)
from ingestion.models import PublicItem, RawRecord
from ingestion.raw_records import latest_copies
from semantic_index.embedding import (
    EmbeddingModel,
    SentenceTransformerEmbeddingModel,
    collection_name_for_model,
)
from semantic_index.indexing import index_public_items
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

DEFAULT_MODALITIES: tuple[int, ...] = (6, 8, 7)
DEFAULT_BATCH_SIZE = 256
_MAX_REASON_CHARS = 500
_BUILD_FAIL_RE = re.compile(
    r"^Failed building purchase (?P<key>[^\s]+)\s+\([^)]+\):\s*(?P<err>.*)$"
)


def default_target_date(now: datetime | None = None) -> date:
    """Return yesterday's date in the Brasília (America/Sao_Paulo) timezone."""
    reference = now if now is not None else timezone.now()
    if timezone.is_naive(reference):
        reference = timezone.make_aware(reference, UTC)
    return reference.astimezone(PNCP_TIMEZONE).date() - timedelta(days=1)


def parse_target_date(value: str | date | None) -> date:
    """Parse a target date string (YYYY-MM-DD) or default to yesterday in Brasília."""
    if value is None:
        return default_target_date()
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raw = str(value).strip()
    if not raw:
        return default_target_date()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError("Date must be in YYYY-MM-DD format") from exc


def default_daily_log_path() -> Path:
    """Return the default out-of-repo JSONL path for nightly index update runs."""
    return Path.home() / ".local" / "state" / "preparatory-phase-support" / "daily_index_runs.jsonl"


def resolve_daily_log_path(
    log_file: str | Path | None,
    *,
    repo_root: Path | None = None,
) -> Path:
    """Resolve the nightly log path and ensure it stays outside the repository."""
    default_path = default_daily_log_path()
    state_dir = default_path.parent
    if log_file:
        path_obj = Path(log_file).expanduser()
        if not path_obj.is_absolute():
            path_obj = state_dir / path_obj
    else:
        path_obj = default_path
    resolved = path_obj.resolve()
    root = (repo_root or Path(settings.BASE_DIR).resolve().parent).resolve()
    if resolved.is_relative_to(root):
        raise CommandError(f"Daily index log file must be outside the repository: {resolved}")
    return resolved


def _truncate_reason(value: Any) -> str:
    text = str(value).strip()
    if len(text) <= _MAX_REASON_CHARS:
        return text
    return f"{text[: _MAX_REASON_CHARS - 3]}..."


def _chunked(items: Sequence[str], size: int = 2000) -> list[list[str]]:
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


def _item_endpoint(cnpj: str, ano: int, seq: int) -> str:
    return f"/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens"


def _existing_item_endpoints(candidate_endpoints: Sequence[str]) -> set[str]:
    if not candidate_endpoints:
        return set()
    unique = list(dict.fromkeys(candidate_endpoints))
    found: set[str] = set()
    for chunk in _chunked(unique, 2000):
        found.update(
            RawRecord.objects.filter(endpoint__in=chunk).values_list("endpoint", flat=True)
        )
    return found


@dataclass(slots=True)
class _StoredListingSlice:
    seen_count: int
    records: list[RawRecord]


def _find_complete_day_slices(
    target_dt: date,
    modalities: Sequence[int],
    uf: str | None,
) -> dict[int, _StoredListingSlice]:
    """Return complete stored listing pages for (target_dt, modality) without full scan."""
    day_str = target_dt.strftime("%Y%m%d")
    mod_set = set(modalities)
    target_uf = uf or None

    latest_by_mod_page: dict[int, dict[int, tuple[tuple[datetime, int], RawRecord, list[str]]]] = {}
    listing_qs = RawRecord.objects.filter(
        endpoint=PUB_ENDPOINT,
        status_code=200,
        params__dataInicial=day_str,
        params__dataFinal=day_str,
    ).iterator(chunk_size=200)

    for rec in listing_qs:
        params = rec.params
        payload = rec.payload
        if not isinstance(params, dict) or not isinstance(payload, dict):
            continue
        if (params.get("uf") or None) != target_uf:
            continue
        mod_raw = params.get("codigoModalidadeContratacao")
        if isinstance(mod_raw, bool) or mod_raw is None:
            continue
        try:
            mod = int(mod_raw)
        except TypeError, ValueError:
            continue
        if mod not in mod_set:
            continue

        pagina = params.get("pagina", payload.get("numeroPagina"))
        total_paginas = payload.get("totalPaginas")
        if (
            not isinstance(pagina, int)
            or isinstance(pagina, bool)
            or pagina < 1
            or not isinstance(total_paginas, int)
            or isinstance(total_paginas, bool)
            or total_paginas < 1
        ):
            continue

        data = payload.get("data")
        if not isinstance(data, list):
            continue

        endpoints: list[str] = []
        valid = True
        for pub in data:
            if not isinstance(pub, dict):
                valid = False
                break
            orgao = pub.get("orgaoEntidade")
            cnpj = orgao.get("cnpj") if isinstance(orgao, dict) else None
            ano = pub.get("anoCompra")
            seq = pub.get("sequencialCompra")
            if not cnpj or not ano or seq is None:
                valid = False
                break
            try:
                endpoints.append(_item_endpoint(str(cnpj), int(ano), int(seq)))
            except TypeError, ValueError:
                valid = False
                break
        if not valid:
            continue

        mod_pages = latest_by_mod_page.setdefault(mod, {})
        order_key = (rec.fetched_at, rec.id)
        prev = mod_pages.get(pagina)
        if prev is None or order_key > prev[0]:
            mod_pages[pagina] = (order_key, rec, endpoints)

    if not latest_by_mod_page:
        return {}

    all_candidate_endpoints: list[str] = []
    for mod_pages in latest_by_mod_page.values():
        for _, _, eps in mod_pages.values():
            all_candidate_endpoints.extend(eps)
    existing_eps = _existing_item_endpoints(all_candidate_endpoints)

    next_day = target_dt + timedelta(days=1)
    day_end_brt = datetime(next_day.year, next_day.month, next_day.day, 0, 0, tzinfo=PNCP_TIMEZONE)

    complete: dict[int, _StoredListingSlice] = {}
    for mod, pages in latest_by_mod_page.items():
        first = pages.get(1)
        if first is None:
            continue
        total_pages = first[1].payload.get("totalPaginas")
        if not isinstance(total_pages, int) or total_pages < 1:
            continue
        is_complete = True
        seen_count = 0
        slice_records: list[RawRecord] = []
        for p_num in range(1, total_pages + 1):
            entry = pages.get(p_num)
            if entry is None:
                is_complete = False
                break
            order_key, rec, eps = entry
            if rec.payload.get("totalPaginas") != total_pages:
                is_complete = False
                break
            page_fetched_at = order_key[0]
            if timezone.is_naive(page_fetched_at):
                page_fetched_at = timezone.make_aware(page_fetched_at, UTC)
            if page_fetched_at < day_end_brt:
                is_complete = False
                break
            if any(ep not in existing_eps for ep in eps):
                is_complete = False
                break
            seen_count += len(eps)
            slice_records.append(rec)

        if is_complete:
            complete[mod] = _StoredListingSlice(seen_count=seen_count, records=slice_records)

    return complete


def _count_stored_items_for_endpoints(endpoints: Sequence[str]) -> int:
    """Count deduplicated PNCP items stored in RawRecord for the given endpoints (read-only)."""
    if not endpoints:
        return 0
    unique_eps = list(dict.fromkeys(endpoints))
    by_ep: dict[str, list[RawRecord]] = {}
    for chunk in _chunked(unique_eps, 2000):
        for rec in RawRecord.objects.filter(endpoint__in=chunk, status_code=200).iterator(
            chunk_size=1000
        ):
            by_ep.setdefault(rec.endpoint, []).append(rec)

    total = 0
    for recs in by_ep.values():
        for rec in latest_copies(recs):
            if isinstance(rec.payload, list):
                total += len(rec.payload)
    return total


def _parse_modalities(raw_mod: Any) -> list[int]:
    if raw_mod is None:
        return list(DEFAULT_MODALITIES)
    if isinstance(raw_mod, int):
        return [raw_mod]
    if isinstance(raw_mod, str):
        parsed = [int(p) for p in raw_mod.replace(",", " ").split() if p]
        return parsed or list(DEFAULT_MODALITIES)
    if isinstance(raw_mod, (list, tuple)):
        modalities: list[int] = []
        for item in raw_mod:
            if isinstance(item, int):
                modalities.append(item)
            elif isinstance(item, str):
                for part in item.replace(",", " ").split():
                    if part:
                        modalities.append(int(part))
        return modalities or list(DEFAULT_MODALITIES)
    return list(DEFAULT_MODALITIES)


def append_daily_log_entry(log_path: Path, entry: dict[str, Any]) -> None:
    """Append a single JSONL record for a daily index update run."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_daily_index_log(
    log_path: Path,
    *,
    target_date: str | None = None,
    last: int = 1,
) -> list[dict[str, Any]]:
    """Read recorded daily index update runs from a JSONL file."""
    if not log_path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    with log_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            entries.append(json.loads(stripped))
    if target_date is not None:
        entries = [entry for entry in entries if entry.get("target_date") == target_date]
    if last > 0:
        return entries[-last:]
    return entries


def format_daily_log_entry(entry: dict[str, Any]) -> str:
    """Format a nightly log entry into a concise human-readable report."""
    counts = entry.get("counts") or {}
    failures = entry.get("failures") or []
    lines = [
        f"Target date: {entry.get('target_date')}",
        f"Status: {entry.get('status')}",
        f"Started at: {entry.get('started_at')}",
        f"Finished at: {entry.get('finished_at')}",
        f"Duration: {entry.get('duration_seconds')}s",
        f"Collection: {entry.get('collection_name')}",
        (
            f"Purchases: seen={counts.get('publications_seen', 0)}, "
            f"fetched={counts.get('purchases_fetched', 0)}, "
            f"skipped={counts.get('purchases_skipped', 0)}, "
            f"failed={counts.get('purchases_failed', 0)}"
        ),
        (
            f"Items: fetched={counts.get('items_fetched', 0)}, "
            f"built={counts.get('items_built', 0)}, "
            f"in_slice={counts.get('items_in_slice', 0)}, "
            f"build_failed_purchases={counts.get('build_failed_purchases', 0)}"
        ),
        f"Points indexed: {counts.get('points_indexed', 0)}",
    ]
    if not failures:
        lines.append("Failures: none")
    else:
        lines.append(f"Failures ({len(failures)}):")
        for idx, failure in enumerate(failures, start=1):
            key_info = failure.get("pncp_key") or failure.get("control") or "slice"
            lines.append(f"  {idx}. [{failure.get('stage')}] {key_info}: {failure.get('reason')}")
    return "\n".join(lines)


def run_daily_index_update(
    *,
    target_date_raw: str | date | None = None,
    dry_run: bool = False,
    model_name: str = SYSTEM_EMBEDDING_MODEL.name,
    revision: str | None = None,
    uf: str | None = None,
    modality: Any = None,
    concurrency: int = 3,
    rate_limit: float = 2.0,
    request_timeout: float = 30.0,
    base_url: str = DEFAULT_PNCP_BASE_URL,
    refetch_listings: bool = False,
    batch_size: int = DEFAULT_BATCH_SIZE,
    log_file: str | Path | None = None,
    transport: TransportCallable | None = None,
    embedding_model: EmbeddingModel | None = None,
    qdrant_client: Any = None,
    stdout_write: Callable[[str], None] | None = None,
    stderr_write: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Execute one daily PNCP fetch, PublicItem build, and Qdrant index update for a date slice."""
    out = stdout_write or (lambda _msg: None)
    err_out = stderr_write or (lambda _msg: None)

    target_dt = parse_target_date(target_date_raw)
    if model_name != SYSTEM_EMBEDDING_MODEL.name and not revision:
        raise CommandError(
            f"--revision is required when --model differs from {SYSTEM_EMBEDDING_MODEL.name}."
        )
    effective_revision = revision or SYSTEM_EMBEDDING_MODEL.revision

    if not math.isfinite(request_timeout) or request_timeout <= 0:
        raise CommandError("--request-timeout must be a positive, finite number of seconds")
    if batch_size <= 0:
        raise CommandError("--batch-size must be a positive integer.")

    modalities = _parse_modalities(modality)
    clamped_concurrency = max(1, min(4, int(concurrency or 3)))
    resolved_log_path = resolve_daily_log_path(log_file)

    active_transport = transport
    if active_transport is None:
        active_transport = create_retrying_transport(
            base_transport=functools.partial(urllib_transport, timeout=request_timeout),
            rate_limit=rate_limit,
            log_func=out,
        )
    elif hasattr(active_transport, "log_func") and active_transport.log_func is None:
        active_transport.log_func = out

    collection_name = collection_name_for_model(
        embedding_model
        if embedding_model is not None
        else SimpleNamespace(name=model_name, revision=effective_revision)
    )

    started_at = timezone.now().astimezone(PNCP_TIMEZONE)
    start_mono = time.monotonic()

    publications_seen = 0
    purchases_fetched = 0
    purchases_skipped = 0
    purchases_failed = 0
    items_fetched = 0
    items_built = 0
    build_failed_purchases = 0
    items_in_slice = 0
    points_indexed = 0
    failures: list[dict[str, Any]] = []
    fatal_error: Exception | None = None

    day_str = target_dt.strftime("%Y%m%d")
    day_dash = target_dt.isoformat()

    out(
        f"Running daily index update for {day_dash} "
        f"(UF={uf or 'ALL'}, modalities={modalities}, dry_run={dry_run})..."
    )

    try:
        day_pub_records: list[RawRecord] = []
        complete_slices = (
            {} if refetch_listings else _find_complete_day_slices(target_dt, modalities, uf)
        )

        # Stage 1: Fetch PNCP publications and items for target_dt
        for mod in modalities:
            if mod in complete_slices:
                stored_slice = complete_slices[mod]
                publications_seen += stored_slice.seen_count
                purchases_skipped += stored_slice.seen_count
                day_pub_records.extend(stored_slice.records)
                if dry_run:
                    stored_eps: list[str] = []
                    for rec in stored_slice.records:
                        for pub in rec.payload.get("data", []):
                            cnpj = str(pub["orgaoEntidade"]["cnpj"])
                            ano = int(pub["anoCompra"])
                            seq = int(pub["sequencialCompra"])
                            stored_eps.append(_item_endpoint(cnpj, ano, seq))
                    items_fetched += _count_stored_items_for_endpoints(stored_eps)
                out(
                    f"[{day_dash} modality {mod}] seen: {stored_slice.seen_count}, "
                    f"fetched: 0, skipped: {stored_slice.seen_count}, failed: 0 (complete)"
                )
                continue

            pub_params: dict[str, Any] = {
                "dataInicial": day_str,
                "dataFinal": day_str,
                "codigoModalidadeContratacao": mod,
            }
            if uf:
                pub_params["uf"] = uf

            try:
                pub_records = fetch_publications(
                    params=pub_params,
                    transport=active_transport,
                    base_url=base_url,
                    save=not dry_run,
                )
            except Exception as exc:
                reason = _truncate_reason(exc)
                failures.append(
                    {
                        "stage": "fetch_publications",
                        "pncp_key": None,
                        "control": f"{day_dash}/modality-{mod}",
                        "reason": reason,
                    }
                )
                fatal_error = CommandError(f"Failed to fetch publications from PNCP: {exc}")
                raise fatal_error from exc

            day_pub_records.extend(pub_records)

            all_publications: list[dict[str, Any]] = []
            for pub_record in pub_records:
                data = pub_record.payload.get("data", [])
                if isinstance(data, list):
                    all_publications.extend(data)

            publications_seen += len(all_publications)

            candidate_endpoints: list[str] = []
            parsed_pubs: list[tuple[tuple[str, int, int], str, dict[str, Any]]] = []
            seen_in_mod: set[tuple[str, int, int]] = set()
            mod_failed = 0
            mod_skipped = 0
            mod_fetched = 0

            for pub in all_publications:
                orgao = pub.get("orgaoEntidade") or {}
                cnpj = orgao.get("cnpj") if isinstance(orgao, dict) else None
                ano = pub.get("anoCompra")
                sequencial = pub.get("sequencialCompra")
                controle = pub.get("numeroControlePNCP", "unknown")

                if not cnpj or not ano or sequencial is None:
                    err_out(f"Skipping publication with missing identification: {controle}")
                    purchases_failed += 1
                    mod_failed += 1
                    failures.append(
                        {
                            "stage": "fetch_items",
                            "pncp_key": None,
                            "control": str(controle),
                            "reason": "Missing identification",
                        }
                    )
                    continue

                pkey = (str(cnpj), int(ano), int(sequencial))
                if pkey in seen_in_mod:
                    mod_skipped += 1
                    purchases_skipped += 1
                    continue
                seen_in_mod.add(pkey)
                candidate_endpoints.append(_item_endpoint(*pkey))
                parsed_pubs.append((pkey, str(controle), pub))

            existing_eps = _existing_item_endpoints(candidate_endpoints)
            already_stored_eps: list[str] = []
            pending_pubs: list[tuple[str, int, int, str]] = []

            for pkey, controle, _pub in parsed_pubs:
                ep = _item_endpoint(*pkey)
                if ep in existing_eps:
                    mod_skipped += 1
                    purchases_skipped += 1
                    already_stored_eps.append(ep)
                else:
                    pending_pubs.append((pkey[0], pkey[1], pkey[2], controle))

            if dry_run and already_stored_eps:
                items_fetched += _count_stored_items_for_endpoints(already_stored_eps)

            def _fetch_single(entry: tuple[str, int, int, str]):
                c, a, s, ctrl = entry
                try:
                    it_records = fetch_items(
                        cnpj=c,
                        ano=a,
                        sequencial=s,
                        transport=active_transport,
                        base_url=base_url,
                        save=False,
                    )
                    it_count = sum(
                        len(r.payload) for r in it_records if isinstance(r.payload, list)
                    )
                    return (c, a, s, it_records, it_count, None, ctrl, False)
                except PncpResponseError as exc:
                    return (c, a, s, [], 0, exc, ctrl, exc.status == 404)
                except Exception as exc:
                    return (c, a, s, [], 0, exc, ctrl, False)

            if pending_pubs:
                if clamped_concurrency == 1:
                    results = [_fetch_single(p) for p in pending_pubs]
                else:
                    with concurrent.futures.ThreadPoolExecutor(
                        max_workers=clamped_concurrency
                    ) as executor:
                        results = list(executor.map(_fetch_single, pending_pubs))

                records_to_save: list[RawRecord] = []
                for c, a, s, it_recs, it_cnt, err, ctrl, is_404 in results:
                    if err is not None:
                        err_out(f"Skipping publication {ctrl} due to items error: {err}")
                        purchases_failed += 1
                        mod_failed += 1
                        failures.append(
                            {
                                "stage": "fetch_items",
                                "pncp_key": f"{c}/{a}/{s}",
                                "control": ctrl,
                                "reason": _truncate_reason(err),
                            }
                        )
                        if is_404 and not dry_run:
                            records_to_save.append(
                                RawRecord(
                                    endpoint=_item_endpoint(c, a, s),
                                    params={},
                                    fetched_at=timezone.now(),
                                    payload={"status": 404, "message": str(err)},
                                    status_code=404,
                                )
                            )
                    else:
                        if not dry_run:
                            records_to_save.extend(it_recs)
                        items_fetched += it_cnt
                        purchases_fetched += 1
                        mod_fetched += 1

                if records_to_save and not dry_run:
                    with transaction.atomic():
                        RawRecord.objects.bulk_create(records_to_save)

            out(
                f"[{day_dash} modality {mod}] seen: {len(all_publications)}, "
                f"fetched: {mod_fetched}, skipped: {mod_skipped}, failed: {mod_failed}"
            )

        if dry_run:
            items_in_slice = items_fetched
        else:
            # Stage 2: Build PublicItem records strictly for target_dt
            def _on_build_error(msg: str) -> None:
                err_out(msg)
                match = _BUILD_FAIL_RE.match(msg)
                if match:
                    failures.append(
                        {
                            "stage": "build_public_items",
                            "pncp_key": match.group("key"),
                            "control": None,
                            "reason": _truncate_reason(match.group("err")),
                        }
                    )
                else:
                    failures.append(
                        {
                            "stage": "build_public_items",
                            "pncp_key": None,
                            "control": None,
                            "reason": _truncate_reason(msg),
                        }
                    )

            try:
                build_res = build_public_items(
                    start=target_dt,
                    end=target_dt,
                    failed_purchases_file=None,
                    on_error=_on_build_error,
                    pub_records=day_pub_records,
                    include_results=False,
                )
            except Exception as exc:
                failures.append(
                    {
                        "stage": "build_public_items",
                        "pncp_key": None,
                        "control": None,
                        "reason": _truncate_reason(exc),
                    }
                )
                fatal_error = CommandError(f"Failed to build public items: {exc}")
                raise fatal_error from exc

            items_built = build_res.built_count
            build_failed_purchases = build_res.failed_count

            # Stage 3: Index ONLY target_dt's PublicItem slice in Qdrant
            items_qs = PublicItem.objects.filter(published_on=target_dt).order_by("pk")
            items_in_slice = items_qs.count()

            if items_in_slice > 0:
                try:
                    model = embedding_model
                    if model is None:
                        if model_name == SYSTEM_EMBEDDING_MODEL.name:
                            model = SentenceTransformerEmbeddingModel(
                                **{
                                    **SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs(),
                                    "revision": effective_revision,
                                }
                            )
                        else:
                            model = SentenceTransformerEmbeddingModel(
                                model_name=model_name,
                                revision=effective_revision,
                            )

                    client = (
                        qdrant_client
                        if qdrant_client is not None
                        else semantic_index.get_qdrant_client(timeout=60)
                    )
                    points_indexed = index_public_items(
                        model=model,
                        items=items_qs,
                        client=client,
                        batch_size=batch_size,
                    )
                except Exception as exc:
                    failures.append(
                        {
                            "stage": "index_public_items",
                            "pncp_key": None,
                            "control": None,
                            "reason": _truncate_reason(exc),
                        }
                    )
                    fatal_error = CommandError(f"Failed to index public items into Qdrant: {exc}")
                    raise fatal_error from exc

    finally:
        finished_at = timezone.now().astimezone(PNCP_TIMEZONE)
        duration_seconds = round(time.monotonic() - start_mono, 2)
        if fatal_error is not None:
            status = "failed"
        elif failures:
            status = "partial_failure"
        else:
            status = "success"

        log_entry: dict[str, Any] = {
            "target_date": day_dash,
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "duration_seconds": duration_seconds,
            "status": status,
            "modalities": modalities,
            "uf": uf,
            "collection_name": collection_name,
            "counts": {
                "publications_seen": publications_seen,
                "purchases_fetched": purchases_fetched,
                "purchases_skipped": purchases_skipped,
                "purchases_failed": purchases_failed,
                "items_fetched": items_fetched,
                "items_built": items_built,
                "build_failed_purchases": build_failed_purchases,
                "items_in_slice": items_in_slice,
                "points_indexed": points_indexed,
            },
            "failures": failures,
        }
        if not dry_run:
            append_daily_log_entry(resolved_log_path, log_entry)

    out("\n--- Daily Index Update Summary ---")
    if dry_run:
        out("Dry run: no database or Qdrant writes performed.")
    out(f"Target date: {day_dash}")
    out(f"Publications: {publications_seen}")
    out(
        f"Purchases: fetched={purchases_fetched}, skipped={purchases_skipped}, "
        f"failed={purchases_failed}"
    )
    out(f"Items: {items_fetched if dry_run else items_in_slice}")
    out(f"Built items: {items_built}")
    out(f"Points indexed: {points_indexed}")
    out(f"Failures: {len(failures)}")
    out(f"Elapsed: {duration_seconds:.2f}s")

    if failures:
        raise CommandError(f"update_daily_index completed with {len(failures)} failure(s)")

    return log_entry
