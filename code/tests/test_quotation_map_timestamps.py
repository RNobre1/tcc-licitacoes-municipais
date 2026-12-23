"""Quotation map timestamps (OpenTimestamps). No network: the calendar is a fake."""

import datetime
import hashlib
import threading
import time
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.urls import reverse
from django.utils import timezone
from opentimestamps.calendar import CommitmentNotFoundError
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
from opentimestamps.core.op import OpSHA256
from opentimestamps.core.serialize import BytesDeserializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile, Timestamp
from quotation_map_factories import closed_procurement

from pricing import issuance
from pricing import quotation_map_stamp as stamp
from pricing.models import IssuedQuotationMap, PriceSurvey, QuotationMapTimestamp
from pricing.quotation_map_section import build_quotation_map_section
from pricing.views import summarize_procurement_estimation

pytestmark = pytest.mark.django_db

RESPONSIBLE = "Responsável Fictício"
AGGREGATORS = {
    "https://a.pool.opentimestamps.org",
    "https://b.pool.opentimestamps.org",
    "https://a.pool.eternitywall.com",
    "https://ots.btc.catallaxy.com",
}
CALENDAR_A = "https://alice.btc.calendar.opentimestamps.org"
CALENDAR_B = "https://bob.btc.calendar.eternitywall.com"
EVIL = "https://evil.example.com"
BLOCK = 123456


def _fake_pdf(document):
    return b"%PDF-1.7 documento ficticio"


def _issue(django_user_model, username="emissor-carimbo"):
    proc = closed_procurement()
    user = django_user_model.objects.create(username=username)
    return issuance.issue_quotation_map(
        proc.id, user=user, research_responsible=RESPONSIBLE, render_pdf=_fake_pdf
    )


@pytest.fixture
def issued(django_user_model):
    return _issue(django_user_model)


@pytest.fixture
def stamping_on(settings):
    settings.QUOTATION_MAP_STAMPING_ENABLED = True
    return settings


@pytest.fixture
def calendars(monkeypatch):
    """Replaces RemoteCalendar with a fake that answers from `submit` and `get` tables."""
    registry = {"submit": {}, "get": {}, "calls": []}

    class FakeRemoteCalendar:
        def __init__(self, url, user_agent=None):
            self.url = url
            self.user_agent = user_agent

        def submit(self, digest, timeout=None):
            registry["calls"].append(("submit", self.url, self.user_agent))
            return registry["submit"][self.url](digest)

        def get_timestamp(self, commitment, timeout=None):
            registry["calls"].append(("get", self.url, self.user_agent))
            return registry["get"][self.url](commitment)

    monkeypatch.setattr(stamp, "RemoteCalendar", FakeRemoteCalendar)
    return registry


def _pending(digest: bytes, uri: str) -> Timestamp:
    answer = Timestamp(digest)
    answer.attestations.add(PendingAttestation(uri))
    return answer


def _answer_with(registry, aggregator, calendar_uri):
    """The aggregator answers with a pending attestation naming the calendar that will commit."""
    registry["submit"][aggregator] = lambda digest: _pending(digest, calendar_uri)


def _refuse(message="sem resposta"):
    def refuse(*_args):
        raise OSError(message)

    return refuse


def _bitcoin(commitment: bytes) -> Timestamp:
    confirmed = Timestamp(commitment)
    confirmed.attestations.add(BitcoinBlockHeaderAttestation(BLOCK))
    return confirmed


def _section(issued):
    proc = issued.procurement
    price_survey = PriceSurvey.objects.get(procurement=proc)
    summary = summarize_procurement_estimation(proc, price_survey=price_survey)
    return build_quotation_map_section(proc, price_survey=price_survey, summary=summary)


def _load(row: QuotationMapTimestamp) -> DetachedTimestampFile:
    return DetachedTimestampFile.deserialize(BytesDeserializationContext(bytes(row.proof)))


def test_constants_match_the_official_client_and_the_library_whitelist():
    assert set(stamp.SUBMIT_CALENDARS) == AGGREGATORS
    assert stamp.TOTAL_TIMEOUT_SECONDS == 5
    assert stamp.MIN_ANSWERS == 2
    assert stamp.USER_AGENT == "python-opentimestamps"


def test_proof_is_about_the_canonical_file_and_names_the_calendars_that_answered(
    issued, calendars, stamping_on
):
    digest = bytes.fromhex(issued.canonical_sha256)
    assert digest == hashlib.sha256(issued.canonical_text.encode("utf-8")).digest()
    _answer_with(calendars, "https://a.pool.opentimestamps.org", CALENDAR_A)
    _answer_with(calendars, "https://b.pool.opentimestamps.org", CALENDAR_B)
    calendars["submit"]["https://a.pool.eternitywall.com"] = _refuse()
    calendars["submit"]["https://ots.btc.catallaxy.com"] = _refuse()

    assert stamp.submit_proof(issued) is True

    row = QuotationMapTimestamp.objects.get(issued_map=issued)
    detached = _load(row)
    assert detached.file_digest == digest
    uris = {
        attestation.uri
        for _msg, attestation in detached.timestamp.all_attestations()
        if isinstance(attestation, PendingAttestation)
    }
    assert uris == {CALENDAR_A, CALENDAR_B}
    assert row.sent_at is not None
    assert row.confirmed_at is None and row.block_height is None


def test_only_the_public_aggregators_are_asked_with_a_generic_user_agent(
    issued, calendars, stamping_on
):
    for url in AGGREGATORS:
        _answer_with(calendars, url, CALENDAR_A)

    stamp.submit_proof(issued)

    asked = [(url, ua) for kind, url, ua in calendars["calls"] if kind == "submit"]
    assert {url for url, _ua in asked} == AGGREGATORS
    assert {ua for _url, ua in asked} == {"python-opentimestamps"}


def test_fewer_than_two_answers_keep_the_stamp_pending(issued, calendars, stamping_on):
    _answer_with(calendars, "https://a.pool.opentimestamps.org", CALENDAR_A)
    for url in AGGREGATORS - {"https://a.pool.opentimestamps.org"}:
        calendars["submit"][url] = _refuse()

    assert stamp.submit_proof(issued) is False

    assert not QuotationMapTimestamp.objects.filter(issued_map=issued).exists()
    assert _section(issued).versions[0].stamp_label == "carimbo pendente"


def test_a_hanging_calendar_cannot_hold_the_request_past_the_total_budget(
    issued, calendars, stamping_on, monkeypatch
):
    monkeypatch.setattr(stamp, "TOTAL_TIMEOUT_SECONDS", 0.3)
    release = threading.Event()

    def hang(_digest):
        release.wait(timeout=10)
        raise OSError("tarde demais")

    for url in AGGREGATORS:
        calendars["submit"][url] = hang

    started = time.monotonic()
    try:
        assert stamp.submit_proof(issued) is False
    finally:
        release.set()
    assert time.monotonic() - started < 1.5
    assert not QuotationMapTimestamp.objects.filter(issued_map=issued).exists()


def test_upgrade_asks_only_whitelisted_calendars_and_records_the_block(
    issued, calendars, stamping_on
):
    _answer_with(calendars, "https://a.pool.opentimestamps.org", CALENDAR_A)
    _answer_with(calendars, "https://b.pool.opentimestamps.org", CALENDAR_B)
    calendars["submit"]["https://a.pool.eternitywall.com"] = lambda d: _pending(d, EVIL)
    calendars["submit"]["https://ots.btc.catallaxy.com"] = lambda d: _pending(d, CALENDAR_A)
    calendars["get"][CALENDAR_A] = _bitcoin
    calendars["get"][CALENDAR_B] = _bitcoin
    calendars["get"][EVIL] = _bitcoin
    stamp.submit_proof(issued)
    row = QuotationMapTimestamp.objects.get(issued_map=issued)

    assert stamp.upgrade_proof(row) is True

    asked = {url for kind, url, _ua in calendars["calls"] if kind == "get"}
    assert EVIL not in asked
    assert CALENDAR_A in asked
    row.refresh_from_db()
    assert row.block_height == BLOCK
    assert row.confirmed_at is not None
    assert _section(issued).versions[0].stamp_label == f"carimbo confirmado no bloco {BLOCK}"


def test_calendar_that_has_not_committed_yet_keeps_the_stamp_waiting(
    issued, calendars, stamping_on
):
    _answer_with(calendars, "https://a.pool.opentimestamps.org", CALENDAR_A)
    _answer_with(calendars, "https://b.pool.opentimestamps.org", CALENDAR_B)
    calendars["submit"]["https://a.pool.eternitywall.com"] = _refuse()
    calendars["submit"]["https://ots.btc.catallaxy.com"] = _refuse()
    stamp.submit_proof(issued)
    row = QuotationMapTimestamp.objects.get(issued_map=issued)

    def not_yet(_commitment):
        raise CommitmentNotFoundError("ainda sem bloco")

    calendars["get"][CALENDAR_A] = not_yet
    calendars["get"][CALENDAR_B] = not_yet

    assert stamp.upgrade_proof(row) is False
    row.refresh_from_db()
    assert row.confirmed_at is None
    assert _section(issued).versions[0].stamp_label == "carimbo enviado, aguardando confirmação"


def test_a_calendar_answer_for_another_digest_does_not_count_towards_the_two_answers(
    issued, calendars, stamping_on
):
    _answer_with(calendars, "https://a.pool.opentimestamps.org", CALENDAR_A)
    wrong = Timestamp(hashlib.sha256(b"outro documento").digest())
    wrong.attestations.add(PendingAttestation(CALENDAR_B))
    calendars["submit"]["https://b.pool.opentimestamps.org"] = lambda _digest: wrong
    for url in AGGREGATORS - {
        "https://a.pool.opentimestamps.org",
        "https://b.pool.opentimestamps.org",
    }:
        calendars["submit"][url] = _refuse()

    assert stamp.submit_proof(issued) is False
    assert not QuotationMapTimestamp.objects.filter(issued_map=issued).exists()


def test_command_leaves_a_confirmed_stamp_as_it_is_and_asks_no_calendar(
    issued, calendars, stamping_on
):
    digest = bytes.fromhex(issued.canonical_sha256)
    confirmed_at = datetime.datetime(2026, 11, 2, 12, 0, tzinfo=datetime.UTC)
    proof = stamp._serialize(DetachedTimestampFile(OpSHA256(), _bitcoin(digest)))
    QuotationMapTimestamp.objects.create(
        issued_map=issued,
        proof=proof,
        sent_at=confirmed_at,
        confirmed_at=confirmed_at,
        block_height=BLOCK,
    )
    out = StringIO()

    call_command("update_quotation_map_timestamps", stdout=out)

    row = QuotationMapTimestamp.objects.get(issued_map=issued)
    assert row.confirmed_at == confirmed_at
    assert "already confirmed: 1" in out.getvalue()
    assert calendars["calls"] == []


def test_confirmed_row_keeps_instant_and_height_together(issued):
    with pytest.raises(IntegrityError), transaction.atomic():
        QuotationMapTimestamp.objects.create(
            issued_map=issued,
            proof=b"prova",
            sent_at=timezone.now(),
            confirmed_at=timezone.now(),
            block_height=None,
        )


def test_timestamp_row_is_one_per_document_and_may_be_updated(issued):
    row = QuotationMapTimestamp.objects.create(
        issued_map=issued, proof=b"prova", sent_at=timezone.now()
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        QuotationMapTimestamp.objects.create(
            issued_map=issued, proof=b"outra", sent_at=timezone.now()
        )
    row.proof = b"prova atualizada"
    row.save(update_fields=["proof"])
    row.refresh_from_db()
    assert bytes(row.proof) == b"prova atualizada"


def test_disabled_setting_means_no_network_at_all(issued, calendars, settings):
    settings.QUOTATION_MAP_STAMPING_ENABLED = False

    def must_not_be_called(*_args):
        raise AssertionError("a rede não deveria ser usada")

    for url in AGGREGATORS:
        calendars["submit"][url] = must_not_be_called
        calendars["get"][url] = must_not_be_called

    out = StringIO()
    call_command("update_quotation_map_timestamps", stdout=out)

    assert calendars["calls"] == []
    assert "is off" in out.getvalue()


def test_command_prints_counts_only_and_one_failure_does_not_stop_the_others(
    django_user_model, calendars, stamping_on, monkeypatch
):
    first = _issue(django_user_model, "emissor-um")
    second = _issue(django_user_model, "emissor-dois")
    real_submit = stamp.submit_proof

    def fail_first(record):
        if record.pk == first.pk:
            raise RuntimeError("falha interna")
        return real_submit(record)

    monkeypatch.setattr(stamp, "submit_proof", fail_first)
    for url in AGGREGATORS:
        calendars["submit"][url] = lambda digest: _pending(digest, CALENDAR_A)

    out = StringIO()
    call_command("update_quotation_map_timestamps", stdout=out)

    text = out.getvalue()
    assert QuotationMapTimestamp.objects.filter(issued_map=second).exists()
    assert not QuotationMapTimestamp.objects.filter(issued_map=first).exists()
    assert first.canonical_sha256 not in text
    assert second.canonical_sha256 not in text
    assert "Responsável" not in text
    assert "falha interna" not in text
    assert "sent: 1" in text
    assert "errors: 1" in text


def _post_issue(client, proc):
    return client.post(
        reverse("pricing:issue_quotation_map", args=[proc.id]),
        {"research_responsible": RESPONSIBLE},
    )


@pytest.mark.django_db(transaction=True)
def test_stamp_is_sent_after_the_version_is_committed_and_outside_any_transaction(
    logged_in_client, stamping_on, monkeypatch
):
    proc = closed_procurement()
    seen = []

    def record_submit(record):
        seen.append(
            (connection.in_atomic_block, IssuedQuotationMap.objects.filter(pk=record.pk).exists())
        )
        return True

    monkeypatch.setattr(stamp, "submit_proof", record_submit)

    response = _post_issue(logged_in_client, proc)

    assert response.status_code == 302
    assert seen == [(False, True)]


def test_failed_stamp_keeps_the_version_and_the_page_says_pending(
    logged_in_client, calendars, stamping_on
):
    proc = closed_procurement()
    for url in AGGREGATORS:
        calendars["submit"][url] = _refuse()

    response = _post_issue(logged_in_client, proc)

    assert response.status_code == 302
    assert IssuedQuotationMap.objects.filter(procurement=proc, version=1).exists()
    page = logged_in_client.get(reverse("procurement:detail", args=[proc.id]))
    assert "carimbo pendente" in page.content.decode()
    assert "Baixar carimbo" not in page.content.decode()


def test_stamp_download_is_the_stored_proof_and_is_not_found_while_pending(
    logged_in_client, calendars, stamping_on
):
    proc = closed_procurement()
    _post_issue(logged_in_client, proc)
    url = reverse("pricing:quotation_map_download", args=[proc.id, 1, "carimbo"])

    assert logged_in_client.get(url).status_code == 404

    digest = bytes.fromhex(IssuedQuotationMap.objects.get(procurement=proc).canonical_sha256)
    for aggregator in AGGREGATORS:
        _answer_with(calendars, aggregator, CALENDAR_A)
    assert stamp.submit_proof(IssuedQuotationMap.objects.get(procurement=proc)) is True
    row = QuotationMapTimestamp.objects.get(issued_map__procurement=proc)

    response = logged_in_client.get(url)

    assert response.status_code == 200
    assert response["Content-Disposition"] == (
        f'attachment; filename="mapa-de-cotacao-{proc.id}-v1.json.ots"'
    )
    assert response.content == bytes(row.proof)
    assert _load(row).file_digest == digest
    page = logged_in_client.get(reverse("procurement:detail", args=[proc.id]))
    assert "Baixar carimbo" in page.content.decode()


def test_submit_does_nothing_while_the_setting_is_off(issued, calendars, settings):
    settings.QUOTATION_MAP_STAMPING_ENABLED = False
    for url in AGGREGATORS:
        calendars["submit"][url] = _refuse("não deveria ser chamado")

    assert stamp.submit_proof(issued) is False

    assert calendars["calls"] == []
    assert not QuotationMapTimestamp.objects.filter(issued_map=issued).exists()


def test_a_crash_while_stamping_still_redirects_and_keeps_the_version(
    logged_in_client, stamping_on, monkeypatch
):
    proc = closed_procurement()

    def crash(_record):
        raise RuntimeError("queda inesperada")

    monkeypatch.setattr(stamp, "submit_proof", crash)

    response = _post_issue(logged_in_client, proc)

    assert response.status_code == 302
    assert IssuedQuotationMap.objects.filter(procurement=proc, version=1).exists()
