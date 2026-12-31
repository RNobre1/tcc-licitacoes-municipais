import datetime
import logging
import threading
import time
from decimal import Decimal

import pytest
from django.contrib.sessions.models import Session
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from ingestion.models import PublicItem, RawRecord
from pricing import candidates, views
from pricing.estimation import EstimationMethod
from pricing.models import PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def _make_item(
    *,
    short_description: str = "Papel sulfite",
    description: str = "A4 branco, resma com 500 folhas",
) -> RequestedItem:
    proc = Procurement.objects.create(title="Processo de aquisição sintética")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def _make_public_item(pk: int, *, price: str = "26.50") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=10,
        item_number=pk,
        description=f"Papel sulfite A4 candidato {pk}",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(price),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def test_screening_decision_unique_constraint_holds():
    item = _make_item()
    other_item = _make_item(short_description="Caneta", description="Caneta esferográfica azul")

    ScreeningDecision.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
        candidate_id=101,
        decision=ScreeningDecision.Decision.ACCEPT,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            item=item,
            recorded_item_id=item.id,
            item_short_description=item.short_description,
            item_description=item.description,
            candidate_id=101,
            decision=ScreeningDecision.Decision.REJECT,
        )

    # Different candidate on same item is allowed
    ScreeningDecision.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
        candidate_id=102,
        decision=ScreeningDecision.Decision.REJECT,
    )
    # Same candidate on different item is allowed
    ScreeningDecision.objects.create(
        item=other_item,
        recorded_item_id=other_item.id,
        item_short_description=other_item.short_description,
        item_description=other_item.description,
        candidate_id=101,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    assert ScreeningDecision.objects.count() == 3


@pytest.mark.parametrize("invalid_decision", ["", "maybe", "ACCEPT", "banana"])
def test_screening_decision_vocabulary_enforced_by_database_check_constraint(invalid_decision):
    assert ScreeningDecision.Decision.values == ["accept", "reject"]
    item = _make_item()

    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            item=item,
            recorded_item_id=item.id,
            item_short_description=item.short_description,
            item_description=item.description,
            candidate_id=201,
            decision=invalid_decision,
        )


def test_deleting_item_keeps_screening_decisions_with_snapshot_copies():
    item_a = _make_item(
        short_description="Caneta esferográfica",
        description="Caneta azul ponta média 1,0 mm, caixa com 50 unidades",
    )
    item_b = _make_item(
        short_description="Lápis preto",
        description="Lápis grafite nº 2, caixa com 12 unidades",
    )
    item_a_id = item_a.id
    item_b_id = item_b.id

    dec_a1 = ScreeningDecision.objects.create(
        item=item_a,
        recorded_item_id=item_a_id,
        item_short_description=item_a.short_description,
        item_description=item_a.description,
        candidate_id=301,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    ScreeningDecision.objects.create(
        item=item_a,
        recorded_item_id=item_a_id,
        item_short_description=item_a.short_description,
        item_description=item_a.description,
        candidate_id=302,
        decision=ScreeningDecision.Decision.REJECT,
    )
    ScreeningDecision.objects.create(
        item=item_b,
        recorded_item_id=item_b_id,
        item_short_description=item_b.short_description,
        item_description=item_b.description,
        candidate_id=301,
        decision=ScreeningDecision.Decision.REJECT,
    )

    assert dec_a1.created_at is not None
    assert dec_a1.updated_at is not None

    item_a.delete()
    item_b.delete()

    kept_a = list(ScreeningDecision.objects.filter(recorded_item_id=item_a_id).order_by("id"))
    assert len(kept_a) == 2
    for row in kept_a:
        assert row.item is None
        assert row.recorded_item_id == item_a_id
        assert row.item_short_description == "Caneta esferográfica"
        assert row.item_description == "Caneta azul ponta média 1,0 mm, caixa com 50 unidades"
    assert [(row.candidate_id, row.decision) for row in kept_a] == [
        (301, "accept"),
        (302, "reject"),
    ]

    kept_b = ScreeningDecision.objects.get(recorded_item_id=item_b_id)
    assert kept_b.item is None
    assert kept_b.candidate_id == 301
    assert kept_b.decision == "reject"
    assert kept_b.item_short_description == "Lápis preto"


def test_decide_writes_screening_decision_to_db_without_touching_session(client):
    item = _make_item()
    pi = _make_public_item(pk=8101)

    response = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id},
    )

    assert response.status_code == 200
    assert "screening_decisions" not in client.session

    row = ScreeningDecision.objects.get(item=item, candidate_id=pi.id)
    assert row.decision == "accept"
    assert row.recorded_item_id == item.id
    assert row.item_short_description == item.short_description
    assert row.item_description == item.description


def test_decide_unknown_candidate_with_valid_item_returns_404_and_creates_no_rows(client):
    item = _make_item()

    response = client.post(
        reverse("pricing:decide", args=[999999]),
        {"decision": "accept", "item_id": item.id},
    )

    assert response.status_code == 404
    assert ScreeningDecision.objects.count() == 0


def test_decide_atomic_upsert_replaces_decision_and_updates_timestamp(client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(pk=8102)

    t0 = datetime.datetime(2026, 12, 15, 10, 0, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 15, 11, 30, 0, tzinfo=datetime.UTC)
    now = [t0]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    resp1 = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id},
    )
    assert resp1.status_code == 200

    row1 = ScreeningDecision.objects.get(item=item, candidate_id=pi.id)
    assert row1.decision == "accept"
    assert row1.created_at == t0
    assert row1.updated_at == t0

    now[0] = t1
    with CaptureQueriesContext(connection) as queries:
        resp2 = client.post(
            reverse("pricing:decide", args=[pi.id]),
            {"decision": "reject", "item_id": item.id},
        )
    assert resp2.status_code == 200

    write_queries = [
        q["sql"]
        for q in queries
        if "pricing_screeningdecision" in q["sql"] and not q["sql"].lstrip().startswith("SELECT")
    ]
    assert len(write_queries) == 1
    assert "ON CONFLICT" in write_queries[0]

    rows = list(ScreeningDecision.objects.filter(item=item, candidate_id=pi.id))
    assert len(rows) == 1
    assert rows[0].decision == "reject"
    assert rows[0].created_at == t0
    assert rows[0].updated_at == t1
    assert rows[0].updated_at > rows[0].created_at


@pytest.mark.django_db(transaction=True)
def test_decide_concurrent_requests_for_different_candidates_both_survive():
    item = _make_item()
    pi_a = _make_public_item(pk=8103, price="24.00")
    pi_b = _make_public_item(pk=8104, price="26.00")

    barrier = threading.Barrier(2)
    statuses: list[int] = []
    errors: list[BaseException] = []

    def worker(candidate_id: int, decision: str) -> None:
        worker_client = Client()
        try:
            barrier.wait(timeout=5)
            resp = worker_client.post(
                reverse("pricing:decide", args=[candidate_id]),
                {"decision": decision, "item_id": item.id},
            )
            statuses.append(resp.status_code)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    t1 = threading.Thread(target=worker, args=(pi_a.id, "accept"))
    t2 = threading.Thread(target=worker, args=(pi_b.id, "reject"))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not errors
    assert statuses == [200, 200]
    saved = dict(
        ScreeningDecision.objects.filter(item=item).values_list("candidate_id", "decision")
    )
    assert saved == {pi_a.id: "accept", pi_b.id: "reject"}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("round_", range(6))
def test_decide_concurrent_requests_for_same_candidate_leave_one_row_and_no_error(round_):
    item = _make_item()
    pi = _make_public_item(pk=8400 + round_)
    thread_count = 6
    barrier = threading.Barrier(thread_count)
    statuses: list[int] = []
    errors: list[BaseException] = []

    def worker(idx: int) -> None:
        worker_client = Client()
        try:
            barrier.wait(timeout=5)
            resp = worker_client.post(
                reverse("pricing:decide", args=[pi.id]),
                {"decision": "accept" if idx % 2 == 0 else "reject", "item_id": item.id},
            )
            statuses.append(resp.status_code)
        except BaseException as exc:
            errors.append(repr(exc))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(thread_count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert not errors, errors
    assert statuses == [200] * thread_count
    assert ScreeningDecision.objects.filter(item=item, candidate_id=pi.id).count() == 1


def test_build_item_estimate_panel_reads_decisions_from_db():
    item = _make_item()
    pi_in = _make_public_item(pk=8201, price="20.00")
    pi_out = _make_public_item(pk=8202, price="30.00")
    pi_rej = _make_public_item(pk=8203, price="99.00")

    ScreeningDecision.record(item=item, candidate_id=pi_in.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_out.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_rej.id, decision="reject")

    from pricing.candidates import candidate_from_public_item

    estimate, out_of_list_count = views.build_item_estimate_panel(
        item,
        current_candidates=[
            candidate_from_public_item(pi_in, item_id=item.id),
            candidate_from_public_item(pi_rej, item_id=item.id),
        ],
    )

    assert estimate["count"] == 2
    assert estimate["mean"] == Decimal("25.00")
    assert estimate["counted_candidate_ids"] == {pi_in.id, pi_out.id}
    assert out_of_list_count == 1


@pytest.mark.enforce_login
def test_screening_and_decide_write_no_extra_session_keys_and_remove_parser(
    logged_in_client, monkeypatch
):
    from semantic_index.search import ScoredPublicItem

    assert not hasattr(views, "_parse_item_decisions")

    item = _make_item()
    pi = _make_public_item(pk=8501)
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.90)],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(1, datetime.date.today(), datetime.date.today(), is_partial=False),
    )

    screening_url = reverse("pricing:screening", args=[item.id])
    assert logged_in_client.get(screening_url).status_code == 200
    assert (
        logged_in_client.get(
            screening_url,
            {"expected_price": "25,00", "query": "papel sulfite"},
        ).status_code
        == 200
    )

    decide_url = reverse("pricing:decide", args=[pi.id])
    for decision in ("accept", "reject"):
        assert (
            logged_in_client.post(
                decide_url,
                {
                    "decision": decision,
                    "item_id": item.id,
                    "expected_price": "25,00",
                    "query": "papel sulfite",
                },
            ).status_code
            == 200
        )

    # `fresh=1`: a bare opening would resume the last search of this item (A.2) instead of a 200.
    assert logged_in_client.get(f"{screening_url}?fresh=1").status_code == 200

    session_keys = set(logged_in_client.session.keys())
    assert session_keys
    assert all(key.startswith("_auth_") for key in session_keys)
    sessions = list(Session.objects.all())
    assert sessions
    for s in sessions:
        assert all(key.startswith("_auth_") for key in s.get_decoded())


def _columns_holding(needle: str) -> set[tuple[str, str]]:
    """Every (table, column) whose text holds the needle, sessions aside.

    Dates and instants are skipped: the microseconds of any timestamp can hold the digits by
    chance, and a typed value cannot land in such a column.
    """
    with connection.cursor() as cur:
        cur.execute(
            "SELECT c.table_name, c.column_name FROM information_schema.columns c "
            "JOIN information_schema.tables t USING (table_schema, table_name) "
            "WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE' "
            "AND c.table_name <> 'django_session' "
            "AND c.data_type NOT LIKE 'timestamp%' AND c.data_type NOT LIKE 'time %' "
            "AND c.data_type <> 'date'"
        )
        columns = cur.fetchall()
        assert columns
        holding = set()
        for table, column in columns:
            cur.execute(
                f'SELECT EXISTS (SELECT 1 FROM "{table}" WHERE "{column}"::text LIKE %s)',
                [f"%{needle}%"],
            )
            if cur.fetchone()[0]:
                holding.add((table, column))
    return holding


def test_column_scan_finds_a_typed_value_and_ignores_microseconds_of_an_instant():
    from django.db.migrations.recorder import MigrationRecorder

    applied = datetime.datetime(2026, 12, 23, 12, 0, 0, 948219, tzinfo=datetime.UTC)
    MigrationRecorder.Migration.objects.create(app="probe", name="probe", applied=applied)
    assert _columns_holding("48219") == set()

    MigrationRecorder.Migration.objects.create(app="probe", name="typed 48219", applied=applied)
    assert _columns_holding("48219") == {("django_migrations", "name")}


@pytest.mark.enforce_login
def test_expected_price_sentinel_is_stored_only_in_the_presentation_table(
    logged_in_client, monkeypatch, caplog
):
    from semantic_index.search import ScoredPublicItem

    sentinel = "48.219,37"
    item = _make_item()
    pi = _make_public_item(pk=8601)
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.90)],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(1, datetime.date.today(), datetime.date.today(), is_partial=False),
    )

    caplog.set_level(logging.DEBUG)
    assert (
        logged_in_client.get(
            reverse("pricing:screening", args=[item.id]),
            {"expected_price": sentinel},
        ).status_code
        == 200
    )
    assert (
        logged_in_client.post(
            reverse("pricing:decide", args=[pi.id]),
            {"decision": "accept", "item_id": item.id, "expected_price": sentinel},
        ).status_code
        == 200
    )

    # In the presentation table the value lives only in its own column, exactly as typed.
    for needle in ("48219", "48.219"):
        assert _columns_holding(needle) <= {("pricing_screeningpresentation", "expected_price")}
    with connection.cursor() as cur:
        cur.execute("SELECT expected_price FROM pricing_screeningpresentation")
        assert [row[0] for row in cur.fetchall()] == ["48219.37"]

    sessions = list(Session.objects.all())
    assert sessions
    for s in sessions:
        serialized = repr(s.get_decoded())
        assert "48219" not in serialized
        assert "48.219" not in serialized

    assert "48219" not in caplog.text
    assert "48.219" not in caplog.text


def test_screening_rendered_estimate_matches_base_session_output(client, monkeypatch):
    import re

    from django.core.management import call_command

    from semantic_index.search import ScoredPublicItem

    call_command("load_demo_procurements")
    today = datetime.date.today()
    pi_in_1 = PublicItem.objects.create(
        id=9101,
        cnpj="00000000000007",
        year=today.year,
        purchase_sequence=9101,
        item_number=1,
        description="Papel sulfite A4 na lista 1",
        unit="pacote",
        quantity=Decimal("10"),
        agency_name="Órgão A",
        published_on=today,
        awarded_unit_price=Decimal("20.00"),
        estimated_unit_price=Decimal("22.00"),
        secret_budget=False,
        modality=6,
        state="PA",
        item_kind="product",
    )
    pi_in_2 = PublicItem.objects.create(
        id=9102,
        cnpj="00000000000007",
        year=today.year,
        purchase_sequence=9102,
        item_number=1,
        description="Papel sulfite A4 unidade diferente",
        unit="unidade",
        quantity=Decimal("10"),
        agency_name="Órgão B",
        published_on=today,
        awarded_unit_price=Decimal("10.00"),
        estimated_unit_price=Decimal("12.00"),
        secret_budget=False,
        modality=6,
        state="PA",
        item_kind="product",
    )
    pi_in_3 = PublicItem.objects.create(
        id=9103,
        cnpj="00000000000007",
        year=today.year,
        purchase_sequence=9103,
        item_number=1,
        description="Papel sulfite A4 descartado",
        unit="pacote",
        quantity=Decimal("10"),
        agency_name="Órgão C",
        published_on=today,
        awarded_unit_price=Decimal("50.00"),
        estimated_unit_price=Decimal("52.00"),
        secret_budget=False,
        modality=6,
        state="PA",
        item_kind="product",
    )
    pi_out = PublicItem.objects.create(
        id=9104,
        cnpj="00000000000007",
        year=today.year,
        purchase_sequence=9104,
        item_number=1,
        description="Papel sulfite A4 fora da lista",
        unit="pacote",
        quantity=Decimal("10"),
        agency_name="Órgão D",
        published_on=today,
        awarded_unit_price=Decimal("30.00"),
        estimated_unit_price=Decimal("32.00"),
        secret_budget=False,
        modality=6,
        state="PA",
        item_kind="product",
    )
    pi_out_rejected = PublicItem.objects.create(
        id=9105,
        cnpj="00000000000007",
        year=today.year,
        purchase_sequence=9105,
        item_number=1,
        description="Papel sulfite A4 descartado fora da lista",
        unit="pacote",
        quantity=Decimal("10"),
        agency_name="Órgão E",
        published_on=today,
        awarded_unit_price=Decimal("40.00"),
        estimated_unit_price=Decimal("42.00"),
        secret_budget=False,
        modality=6,
        state="PA",
        item_kind="product",
    )

    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [
            ScoredPublicItem(item=pi_in_1, score=0.95),
            ScoredPublicItem(item=pi_in_2, score=0.90),
            ScoredPublicItem(item=pi_in_3, score=0.85),
        ],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(5, today, today, is_partial=False, db_items_count=5),
    )

    for cand_id, dec in (
        (pi_in_1.id, "accept"),
        (pi_in_2.id, "accept"),
        (pi_in_3.id, "reject"),
        (pi_out.id, "accept"),
        (pi_out_rejected.id, "reject"),
    ):
        post_resp = client.post(
            reverse("pricing:decide", args=[cand_id]),
            {"decision": dec, "item_id": "1"},
        )
        assert post_resp.status_code == 200

    resp = client.get(reverse("pricing:screening", args=[1]))
    assert resp.status_code == 200
    html = resp.content.decode()

    assert dict(resp.context["estimate"]) == {
        "mean": Decimal("25"),
        "median": Decimal("25.0000"),
        "min": Decimal("20.00"),
        "count": 2,
        "requires_justification": True,
    }
    assert resp.context["estimate"].counted_candidate_ids == {9104, 9101}
    assert resp.context["out_of_list_accepted_count"] == 1
    assert "Preços que você já aceitou e não estão nesta lista" in html
    assert "Papel sulfite A4 fora da lista" in html

    panel = re.search(r'<section id="estimate-panel".*?</section>', html, re.S).group(0)
    panel_normalized = re.sub(
        r'(<input type="hidden" name="csrfmiddlewaretoken" value=")[^"]*(")',
        r"\1TOKEN\2",
        panel,
    )
    expected_base_panel = (
        '<section id="estimate-panel" class="paper-card estimate-panel" aria-live="polite" '
        'hx-target="body"> '
        "<h2>Valor estimado</h2> "
        '<p class="estimate-method">Falta escolher o método na página do processo.</p> '
        '<div class="estimate-slots" aria-hidden="true">'
        '<i class="filled"></i><i class="filled"></i><i></i></div> '
        '<p class="estimate-count"><strong>Preços no cálculo:</strong> 2</p> '
        '<div class="estimate-grid grid"> '
        '<p> <strong>Média:</strong> <span class="num">R$ 25,00</span> </p> '
        '<p> <strong>Mediana:</strong> <span class="num">R$ 25,00</span> </p> '
        '<p> <strong>Menor valor:</strong> <span class="num">R$ 20,00</span> </p> '
        "</div> "
        '<p class="notice notice-warning"><small>'
        "Menos de três preços: a pesquisa exige justificativa (IN 65/2021, art. 6º, § 5º)."
        "</small></p> "
        '<details class="sample-justification"> '
        "<summary>Justificar menos de três preços</summary> "
        '<form method="post" action="/items/1/sample-justification/" '
        'hx-post="/items/1/sample-justification/" hx-swap="none" '
        'class="sample-justification-form"> '
        '<input type="hidden" name="csrfmiddlewaretoken" value="TOKEN"> '
        '<div class="form-field"> '
        '<label for="id_sample_justification_1">Justificativa do conjunto</label> '
        '<textarea id="id_sample_justification_1" name="sample_justification" rows="2"></textarea> '
        "</div> "
        '<div class="form-actions"> '
        '<button type="submit" id="save-sample-justification" class="btn-outline">'
        "Salvar justificativa</button> "
        "</div> </form> </details> "
        '<details class="item-method"> <summary>Trocar o método neste item</summary> '
        '<form method="post" action="/items/1/method/" '
        'hx-post="/items/1/method/" hx-swap="none" class="item-method-form"> '
        '<input type="hidden" name="csrfmiddlewaretoken" value="TOKEN"> '
        '<div class="form-field"> '
        '<span class="field-label">Método deste item</span> '
        '<div class="method-options"> '
        '<label> <input type="radio" name="estimation_method" value="mean"> Média </label> '
        '<label> <input type="radio" name="estimation_method" value="median"> Mediana </label> '
        '<label> <input type="radio" name="estimation_method" value="min"> Menor valor </label> '
        '<label> <input type="radio" name="estimation_method" value="sanitized_mean"> '
        "Média saneada </label> "
        "</div> </div> "
        '<div class="form-field"> '
        '<label for="id_method_justification_1">Justificativa da troca de método</label> '
        '<textarea id="id_method_justification_1" name="method_justification" rows="2"></textarea> '
        "</div> "
        '<div class="form-actions"> '
        '<button type="submit" id="save-item-method" class="btn-outline">'
        "Salvar método do item</button> "
        "</div> </form> </details> </section>"
    )
    assert " ".join(panel_normalized.split()) == expected_base_panel

    row_9101 = re.search(r'<tr id="candidate-9101".*?</tr>', html, re.S).group(0)
    row_9102 = re.search(r'<tr id="candidate-9102".*?</tr>', html, re.S).group(0)
    row_9103 = re.search(r'<tr id="candidate-9103".*?</tr>', html, re.S).group(0)
    assert '<span class="stamp stamp-accepted">Aceito</span>' in row_9101
    assert "fora do cálculo: unidade diferente" in row_9102
    assert '<span class="stamp stamp-rejected">Descartado</span>' in row_9103


@pytest.mark.enforce_login
def test_decisions_and_estimate_survive_logout_and_new_session(django_user_model, monkeypatch):
    from django.utils.crypto import get_random_string

    from semantic_index.search import ScoredPublicItem

    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)

    item = _make_item()
    pi_a = _make_public_item(pk=8301, price="20.00")
    pi_b = _make_public_item(pk=8302, price="30.00")
    pi_c = _make_public_item(pk=8303, price="50.00")

    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [
            ScoredPublicItem(item=pi_a, score=0.95),
            ScoredPublicItem(item=pi_b, score=0.90),
            ScoredPublicItem(item=pi_c, score=0.85),
        ],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(3, datetime.date.today(), datetime.date.today(), is_partial=False),
    )

    client_a = Client()
    assert (
        client_a.post(
            reverse("login"), {"username": "field-user", "password": password}
        ).status_code
        == 302
    )

    for cand_id, dec in ((pi_a.id, "accept"), (pi_b.id, "accept"), (pi_c.id, "reject")):
        assert (
            client_a.post(
                reverse("pricing:decide", args=[cand_id]),
                {"decision": dec, "item_id": item.id},
            ).status_code
            == 200
        )

    assert client_a.post(reverse("logout")).status_code == 302

    # Fresh client and fresh session after logout
    client_b = Client()
    assert (
        client_b.post(
            reverse("login"), {"username": "field-user", "password": password}
        ).status_code
        == 302
    )

    resp = client_b.get(reverse("pricing:screening", args=[item.id]))
    assert resp.status_code == 200
    assert resp.context["decisions"] == {pi_a.id: "accept", pi_b.id: "accept", pi_c.id: "reject"}
    assert resp.context["estimate"]["count"] == 2
    assert resp.context["estimate"]["mean"] == Decimal("25.00")

    html = resp.content.decode()
    assert "R$ 25,00" in html
    assert "Aceito" in html
    assert "Descartado" in html


def _make_pending_candidate(pk: int, *, estimated: str) -> PublicItem:
    """A candidate whose PNCP result exists but whose awarded price is still missing."""
    pi = PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Candidato pendente {pk}",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal(estimated),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    itens = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/00000000000007/compras/2026/{100 + pk}/itens",
        fetched_at=datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC),
        status_code=200,
        payload=[{"numeroItem": 1, "temResultado": True}],
    )
    pi.raw_records.add(itens)
    return pi


def _awarded_result(price: float) -> RawRecord:
    return RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/1/itens/1/resultados",
        fetched_at=datetime.datetime(2026, 12, 22, 12, 5, tzinfo=datetime.UTC),
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": price,
            }
        ],
    )


def _patch_pncp_lookup(monkeypatch, fake) -> None:
    # The decision reaches PNCP through the view's name; the default fetch uses candidates'.
    monkeypatch.setattr(views, "fetch_item_results_network", fake)
    monkeypatch.setattr(candidates, "fetch_item_results_network", fake)


def _wait_for_lookup_threads() -> None:
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.name.startswith(
            "ThreadPoolExecutor"
        ):
            thread.join(timeout=5)


def test_decide_fetches_the_awarded_price_records_it_and_shows_it(client, monkeypatch):
    item = _make_item()
    pi = _make_pending_candidate(8301, estimated="22.00")
    calls: list[int] = []

    def pncp_lookup(public_item, timeout=None, fetch_fn=None):
        calls.append(public_item.pk)
        return _awarded_result(10.00)

    _patch_pncp_lookup(monkeypatch, pncp_lookup)

    response = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id},
    )

    assert response.status_code == 200
    assert calls == [pi.id]
    pi.refresh_from_db()
    assert pi.awarded_unit_price == Decimal("10.00")
    assert ScreeningDecision.objects.filter(
        item=item, candidate_id=pi.id, decision="accept"
    ).exists()
    assert "R$ 10,00" in response.content.decode()


@pytest.mark.django_db(transaction=True)
def test_decide_answer_after_the_page_budget_changes_neither_price_nor_closing(client, monkeypatch):
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_late = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    item = _make_item()
    proc = item.procurement
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi = _make_pending_candidate(8302, estimated="15.00")
    ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    for pk in (8303, 8304):
        ScreeningDecision.record(
            item=item, candidate_id=_make_public_item(pk, price="20.00").id, decision="accept"
        )
    now[0] = t_close
    PriceSurvey.close(proc)
    closed_at = PriceSurvey.objects.get(procurement=proc).closed_at

    release = threading.Event()

    def late_pncp_lookup(public_item, timeout=None, fetch_fn=None):
        release.wait(timeout=5)
        return _awarded_result(10.00)

    _patch_pncp_lookup(monkeypatch, late_pncp_lookup)
    monkeypatch.setattr(views, "PAGE_FETCH_BUDGET_SECONDS", 0.05)

    now[0] = t_late
    started = time.monotonic()
    response = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id},
    )
    elapsed = time.monotonic() - started
    release.set()
    _wait_for_lookup_threads()

    assert response.status_code == 200
    assert elapsed < 2, "the page must not wait for the lookup past the budget"
    assert "estimado" in response.content.decode()
    pi.refresh_from_db()
    assert pi.awarded_unit_price is None
    assert PriceSurvey.objects.get(procurement=proc).closed_at == closed_at


@pytest.mark.django_db(transaction=True)
def test_second_decision_does_not_open_another_pncp_lookup_after_a_late_answer(client, monkeypatch):
    item = _make_item()
    pi = _make_pending_candidate(8305, estimated="15.00")
    release = threading.Event()
    calls: list[int] = []

    def late_pncp_lookup(public_item, timeout=None, fetch_fn=None):
        calls.append(public_item.pk)
        release.wait(timeout=5)
        return _awarded_result(10.00)

    _patch_pncp_lookup(monkeypatch, late_pncp_lookup)
    monkeypatch.setattr(views, "PAGE_FETCH_BUDGET_SECONDS", 0.05)

    for _ in range(2):
        response = client.post(
            reverse("pricing:decide", args=[pi.id]),
            {"decision": "accept", "item_id": item.id},
        )
        assert response.status_code == 200
    release.set()
    _wait_for_lookup_threads()

    assert calls == [pi.id]
    assert ScreeningDecision.objects.filter(
        item=item, candidate_id=pi.id, decision="accept"
    ).exists()
