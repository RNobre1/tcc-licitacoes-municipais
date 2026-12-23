"""Carimbo de tempo do mapa de cotação: prova OpenTimestamps sobre o SHA-256 do arquivo de dados.

Só o resumo SHA-256 sai da máquina. O envio usa os agregadores públicos do cliente oficial; a
confirmação só consulta os calendários da whitelist padrão da biblioteca, mesmo que a prova aponte
para outro endereço. Com a flag desligada não há nenhuma chamada de rede.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass

from django.conf import settings
from django.utils import timezone
from opentimestamps.calendar import DEFAULT_CALENDAR_WHITELIST, RemoteCalendar
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
from opentimestamps.core.op import OpSHA256
from opentimestamps.core.serialize import BytesDeserializationContext, BytesSerializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile, Timestamp

from pricing.models import IssuedQuotationMap, QuotationMapTimestamp

# Default aggregators of the official OpenTimestamps client, v0.8.0 (otsclient/cmds.py, where
# `stamp` adds them when no calendar is given). They take the digest and answer with a pending
# attestation that names the calendar which will commit it.
SUBMIT_CALENDARS = frozenset(
    {
        "https://a.pool.opentimestamps.org",
        "https://b.pool.opentimestamps.org",
        "https://a.pool.eternitywall.com",
        "https://ots.btc.catallaxy.com",
    }
)
# Generic on purpose: the library default. Nothing of the project, the author or the agency.
USER_AGENT = "python-opentimestamps"
TOTAL_TIMEOUT_SECONDS = 5
MIN_ANSWERS = 2

STATE_PENDING = "carimbo pendente"
STATE_WAITING = "carimbo enviado, aguardando confirmação"


@dataclass(frozen=True)
class StampState:
    label: str
    has_proof: bool


def timestamp_state(row: QuotationMapTimestamp | None) -> StampState:
    """The state the page shows. No row means the digest has not been accepted by any calendar."""
    if row is None:
        return StampState(STATE_PENDING, has_proof=False)
    if row.confirmed_at is None:
        return StampState(STATE_WAITING, has_proof=True)
    return StampState(f"carimbo confirmado no bloco {row.block_height}", has_proof=True)


def _remote(url: str) -> RemoteCalendar:
    return RemoteCalendar(url, user_agent=USER_AGENT)


def _ask_aggregators(digest: bytes) -> list[Timestamp]:
    """Submit the digest to every aggregator at once; keep the answers received in the budget."""
    answers: list[Timestamp] = []
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=len(SUBMIT_CALENDARS))
    try:
        futures = [
            executor.submit(_remote(url).submit, digest, timeout=TOTAL_TIMEOUT_SECONDS)
            for url in sorted(SUBMIT_CALENDARS)
        ]
        done, _not_done = concurrent.futures.wait(futures, timeout=TOTAL_TIMEOUT_SECONDS)
        for future in done:
            if future.exception() is None:
                answers.append(future.result())
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return answers


def _serialize(detached: DetachedTimestampFile) -> bytes:
    ctx = BytesSerializationContext()
    detached.serialize(ctx)
    return ctx.getbytes()


def _deserialize(raw: bytes) -> DetachedTimestampFile:
    return DetachedTimestampFile.deserialize(BytesDeserializationContext(bytes(raw)))


def submit_proof(record: IssuedQuotationMap) -> bool:
    """Send the digest of the canonical file. Store the proof when MIN_ANSWERS calendars answer."""
    if not settings.QUOTATION_MAP_STAMPING_ENABLED:
        return False
    digest = bytes.fromhex(record.canonical_sha256)
    answers = [answer for answer in _ask_aggregators(digest) if answer.msg == digest]
    if len(answers) < MIN_ANSWERS:
        return False
    detached = DetachedTimestampFile(OpSHA256(), Timestamp(digest))
    for answer in answers:
        detached.timestamp.merge(answer)
    QuotationMapTimestamp.objects.update_or_create(
        issued_map=record,
        defaults={
            "proof": _serialize(detached),
            "sent_at": timezone.now(),
            "confirmed_at": None,
            "block_height": None,
        },
    )
    return True


def _upgrade_node(node: Timestamp) -> None:
    for attestation in list(node.attestations):
        if not isinstance(attestation, PendingAttestation):
            continue
        if attestation.uri not in DEFAULT_CALENDAR_WHITELIST:
            continue
        try:
            upgraded = _remote(attestation.uri).get_timestamp(
                node.msg, timeout=TOTAL_TIMEOUT_SECONDS
            )
        except Exception:  # not committed yet (404) or failing: keep waiting, others still asked
            continue
        node.merge(upgraded)
    for child in node.ops.values():
        _upgrade_node(child)


def _bitcoin_height(timestamp: Timestamp) -> int | None:
    for _msg, attestation in timestamp.all_attestations():
        if isinstance(attestation, BitcoinBlockHeaderAttestation):
            return attestation.height
    return None


def upgrade_proof(row: QuotationMapTimestamp) -> bool:
    """Ask the whitelisted calendars for the Bitcoin attestation. True once the block is known."""
    if not settings.QUOTATION_MAP_STAMPING_ENABLED:
        return False
    detached = _deserialize(row.proof)
    _upgrade_node(detached.timestamp)
    raw = _serialize(detached)
    height = _bitcoin_height(detached.timestamp)
    if height is None:
        if raw != bytes(row.proof):
            row.proof = raw
            row.save(update_fields=["proof"])
        return False
    row.proof = raw
    row.confirmed_at = timezone.now()
    row.block_height = height
    row.save(update_fields=["proof", "confirmed_at", "block_height"])
    return True
