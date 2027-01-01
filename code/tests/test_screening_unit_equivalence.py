import datetime
import re
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse

from ingestion.models import PublicItem
from pricing import views
from pricing.models import PriceSurvey, ScreeningDecision, ScreeningDecisionEvent
from pricing.screening_audit import change_screening_decision
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db

CLOSED_AT = datetime.datetime(2026, 11, 1, 12, 0, tzinfo=datetime.UTC)
WARNING = "Unidade diferente da pedida."
CONFIRMED = "unidade equivalente confirmada"
FORM_TEXT = "Por que é equivalente"
JUSTIFICATION = "A descrição do item no PNCP traz a mesma embalagem pedida."


def _item(*, closed: bool = False, unit: str = "CAT:PCT") -> RequestedItem:
    proc = Procurement.objects.create(title="Processo sintético de unidade equivalente")
    if closed:
        PriceSurvey.objects.create(
            procurement=proc,
            started_at=CLOSED_AT - datetime.timedelta(days=1),
            closed_at=CLOSED_AT,
        )
    return RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
        quantity=Decimal("10"),
        unit=unit,
    )


def _public(pk: int, *, unit: str = "pacote", awarded: str | None = "20.00") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Papel sulfite candidato {pk}",
        unit=unit,
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(awarded) if awarded is not None else None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def _serve(monkeypatch, pis: list[PublicItem]) -> None:
    ids = [pi.pk for pi in pis]
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [
            ScoredPublicItem(item=PublicItem.objects.get(pk=pk), score=0.9) for pk in ids
        ],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            len(pis), datetime.date.today(), datetime.date.today(), is_partial=False
        ),
    )


def _panel(item):
    decisions = views.get_item_decisions(item)
    _, candidates, _ = views._load_accepted_candidates(item, item_decisions=decisions)
    return views.build_estimate_panel(item, decisions, candidates=candidates)


def _closed_at(item) -> datetime.datetime | None:
    return PriceSurvey.objects.get(procurement_id=item.procurement_id).closed_at


def _user(django_user_model):
    return django_user_model.objects.create_user(username="servidora-unidade", password="x")


def _act(user, item, pi, action, justification=""):
    return change_screening_decision(
        item=item,
        candidate_id=pi.pk,
        action=action,
        decided_by=user,
        justification=justification,
    )


def _accept(user, item, pi):
    return _act(user, item, pi, ScreeningDecisionEvent.Action.ACCEPT)


def _confirm(user, item, pi, justification=JUSTIFICATION):
    return _act(user, item, pi, ScreeningDecisionEvent.Action.CONFIRM_UNIT, justification)


# ---- The calculation: one rule, and accepting alone never moves a price in another unit


def test_accepting_a_price_in_another_unit_changes_nothing_in_the_calculation(
    django_user_model,
):
    item = _item(closed=True)
    same_a = _public(7401, unit="pacote", awarded="20.00")
    same_b = _public(7402, unit="pacote", awarded="30.00")
    other = _public(7403, unit="UN", awarded="100.00")
    user = _user(django_user_model)
    _accept(user, item, same_a)
    _accept(user, item, same_b)
    before = _panel(item)
    closed_before = _closed_at(item)

    _accept(user, item, other)

    after = _panel(item)
    assert set(after.counted_candidate_ids) == {7401, 7402}
    assert after["mean"] == before["mean"] == Decimal("25.00")
    assert after["count"] == before["count"] == 2
    assert _closed_at(item) == closed_before


def test_a_confirmed_price_counts_and_moves_the_closing_time_of_a_closed_survey(
    django_user_model,
):
    item = _item(closed=True)
    other = _public(7411, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)
    assert _panel(item).counted_candidate_ids == set()

    _confirm(user, item, other)

    panel = _panel(item)
    assert panel.counted_candidate_ids == {7411}
    assert panel.unit_confirmed_candidate_ids == {7411}
    assert _closed_at(item) > CLOSED_AT


def test_withdrawing_a_confirmation_takes_the_price_out_and_moves_the_closing_time(
    django_user_model,
):
    item = _item(closed=True)
    other = _public(7421, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)
    _confirm(user, item, other)
    confirmed_closing = _closed_at(item)

    _act(user, item, other, ScreeningDecisionEvent.Action.WITHDRAW_UNIT)

    assert _panel(item).counted_candidate_ids == set()
    assert _closed_at(item) > confirmed_closing


def test_two_prices_confirmed_at_once_both_count(django_user_model):
    item = _item()
    first = _public(7431, unit="UN", awarded="10.00")
    second = _public(7432, unit="UN", awarded="30.00")
    user = _user(django_user_model)
    _accept(user, item, first)
    _accept(user, item, second)

    _confirm(user, item, first)
    _confirm(user, item, second)

    assert _panel(item).counted_candidate_ids == {7431, 7432}


def test_a_price_is_not_counted_until_the_third_one_is_confirmed(django_user_model):
    item = _item()
    same_a = _public(7441, unit="pacote", awarded="20.00")
    same_b = _public(7442, unit="pacote", awarded="30.00")
    other = _public(7443, unit="UN", awarded="40.00")
    user = _user(django_user_model)
    for pi in (same_a, same_b, other):
        _accept(user, item, pi)
    assert _panel(item).counted_candidate_ids == {7441, 7442}

    _confirm(user, item, other)

    panel = _panel(item)
    assert panel.counted_candidate_ids == {7441, 7442, 7443}
    assert panel["mean"] == Decimal("30.00")


def test_the_sanitized_mean_counts_a_confirmed_price(django_user_model):
    item = _item()
    prices = [("pacote", "20.00"), ("pacote", "21.00"), ("pacote", "22.00")]
    user = _user(django_user_model)
    for n, (unit, awarded) in enumerate(prices):
        _accept(user, item, _public(7450 + n, unit=unit, awarded=awarded))
    other = _public(7460, unit="UN", awarded="21.00")
    _accept(user, item, other)
    _confirm(user, item, other)

    panel = _panel(item)

    assert panel.counted_candidate_ids == {7450, 7451, 7452, 7460}
    assert panel["count"] == 4


def test_a_changed_unit_of_the_item_takes_the_confirmed_price_out_again(django_user_model):
    item = _item()
    other = _public(7470, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)
    _confirm(user, item, other)
    assert _panel(item).counted_candidate_ids == {7470}

    RequestedItem.objects.filter(pk=item.pk).update(unit="CAT:KG")
    item.refresh_from_db()

    assert _panel(item).counted_candidate_ids == set()


def test_the_confirmation_is_for_the_unit_the_item_has_now(django_user_model):
    item = _item()
    other = _public(7471, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)
    _confirm(user, item, other)
    RequestedItem.objects.filter(pk=item.pk).update(unit="CAT:KG")
    item.refresh_from_db()
    assert _panel(item).counted_candidate_ids == set()

    _confirm(user, item, other)

    assert _panel(item).counted_candidate_ids == {7471}


def test_a_price_with_the_same_unit_needs_no_confirmation_and_is_refused_one(django_user_model):
    item = _item()
    same = _public(7480, unit="pacote", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, same)

    with pytest.raises(ValueError):
        _confirm(user, item, same)


def test_an_estimate_or_a_missing_price_cannot_be_confirmed(django_user_model):
    item = _item()
    estimated = _public(7481, unit="UN", awarded=None)
    user = _user(django_user_model)
    _accept(user, item, estimated)

    with pytest.raises(ValueError):
        _confirm(user, item, estimated)


def test_a_price_that_is_not_accepted_cannot_be_confirmed(django_user_model):
    item = _item()
    other = _public(7482, unit="UN", awarded="20.00")
    user = _user(django_user_model)

    with pytest.raises(ValueError):
        _confirm(user, item, other)


def test_the_justification_is_required(django_user_model):
    item = _item()
    other = _public(7483, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)

    with pytest.raises(ValueError):
        _confirm(user, item, other, justification="   ")


# ---- Rejecting clears the confirmation; the events keep the trail


def test_rejecting_clears_the_confirmation_and_accepting_again_asks_again(django_user_model):
    item = _item()
    other = _public(7490, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)
    _confirm(user, item, other)

    _act(user, item, other, ScreeningDecisionEvent.Action.REJECT)
    row = ScreeningDecision.objects.get(item=item, candidate_id=7490)
    assert (row.equivalent_to_unit, row.unit_equivalence_justification) == ("", "")

    _accept(user, item, other)

    assert _panel(item).counted_candidate_ids == set()


def test_a_double_confirmation_writes_one_event(django_user_model):
    item = _item()
    other = _public(7491, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)
    _confirm(user, item, other)

    _confirm(user, item, other)

    assert (
        ScreeningDecisionEvent.objects.filter(
            item=item, candidate_id=7491, action=ScreeningDecisionEvent.Action.CONFIRM_UNIT
        ).count()
        == 1
    )


def test_the_event_keeps_the_justification_and_who_confirmed(django_user_model):
    item = _item()
    other = _public(7492, unit="UN", awarded="20.00")
    user = _user(django_user_model)
    _accept(user, item, other)

    _confirm(user, item, other, justification="Mesma embalagem, segundo o edital.")

    event = ScreeningDecisionEvent.objects.get(
        item=item, candidate_id=7492, action=ScreeningDecisionEvent.Action.CONFIRM_UNIT
    )
    assert event.justification == "Mesma embalagem, segundo o edital."
    assert event.decided_by == user


def test_the_database_refuses_a_confirmation_that_does_not_go_together(django_user_model):
    item = _item()
    base = {"item": item, "recorded_item_id": item.id, "candidate_id": 7493}
    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            **base, decision="reject", equivalent_to_unit="CAT:UN",
            unit_equivalence_justification="x",
        )  # fmt: skip
    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            **base, decision="accept", equivalent_to_unit="CAT:UN",
            unit_equivalence_justification="   ",
        )  # fmt: skip
    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            **base, decision="accept", equivalent_to_unit="",
            unit_equivalence_justification="x",
        )  # fmt: skip


# ---- The screen and the answers of the form (HTTP)


def test_accepting_an_other_unit_price_shows_the_warning_and_keeps_it_out(
    logged_in_client, monkeypatch
):
    item = _item()
    other = _public(7501, unit="UN", awarded="20.00")
    _serve(monkeypatch, [other])
    url = reverse("pricing:decide", args=[other.id])

    response = logged_in_client.post(url, {"decision": "accept", "item_id": item.id})

    html = response.content.decode()
    assert WARNING in html
    assert "Pedido: <b>Pacote</b>" in html
    assert "Neste preço: <b>UN</b>" in html
    assert "É a mesma embalagem" in html
    assert CONFIRMED not in html
    assert _panel(item).counted_candidate_ids == set()


def test_the_warning_stays_after_a_reload_and_for_a_price_outside_the_list(
    logged_in_client, monkeypatch
):
    item = _item()
    on_list = _public(7502, unit="UN", awarded="20.00")
    _serve(monkeypatch, [])
    logged_in_client.post(
        reverse("pricing:decide", args=[on_list.id]), {"decision": "accept", "item_id": item.id}
    )

    html = logged_in_client.get(reverse("pricing:screening", args=[item.id])).content.decode()

    assert WARNING in html
    assert "out-of-list" in html
    assert "out-of-list-candidate-7502-unit-open" in html


def test_the_form_opens_in_place_with_the_justification_and_its_buttons(
    logged_in_client, monkeypatch
):
    item = _item()
    other = _public(7503, unit="UN", awarded="20.00")
    _serve(monkeypatch, [other])
    url = reverse("pricing:unit_equivalence", args=[item.id, other.id])

    response = logged_in_client.get(url)

    html = response.content.decode()
    assert FORM_TEXT in html
    assert f">{JUSTIFICATION}</textarea>" in html
    assert "Incluir no cálculo" in html
    assert "Cancelar" in html
    assert "<form" not in html


def test_confirming_answers_with_the_confirmed_row_and_withdrawing_takes_it_back(
    logged_in_client, monkeypatch
):
    item = _item()
    other = _public(7504, unit="UN", awarded="20.00")
    _serve(monkeypatch, [other])
    logged_in_client.post(
        reverse("pricing:decide", args=[other.id]), {"decision": "accept", "item_id": item.id}
    )
    url = reverse("pricing:unit_equivalence", args=[item.id, other.id])

    confirmed = logged_in_client.post(
        url, {"action": "confirm_unit", "justification": JUSTIFICATION, "item_id": item.id}
    )

    html = confirmed.content.decode()
    assert CONFIRMED in html
    assert "Desfazer" in html
    assert WARNING not in html
    assert _panel(item).counted_candidate_ids == {7504}

    withdrawn = logged_in_client.post(url, {"action": "withdraw_unit", "item_id": item.id})

    assert WARNING in withdrawn.content.decode()
    assert _panel(item).counted_candidate_ids == set()


def test_a_blank_justification_answers_with_the_form_open_and_nothing_changes(
    logged_in_client, monkeypatch
):
    item = _item()
    other = _public(7505, unit="UN", awarded="20.00")
    _serve(monkeypatch, [other])
    logged_in_client.post(
        reverse("pricing:decide", args=[other.id]), {"decision": "accept", "item_id": item.id}
    )
    url = reverse("pricing:unit_equivalence", args=[item.id, other.id])

    response = logged_in_client.post(
        url, {"action": "confirm_unit", "justification": "  ", "item_id": item.id}
    )

    assert response.status_code == 200
    assert "Escreva por que é equivalente." in response.content.decode()
    assert response["HX-Retarget"] == f"#candidate-{other.id}-unit-row"
    assert _panel(item).counted_candidate_ids == set()


def test_the_warning_is_not_shown_for_a_price_with_the_same_unit(logged_in_client, monkeypatch):
    item = _item()
    same = _public(7506, unit="pacote", awarded="20.00")
    _serve(monkeypatch, [same])

    response = logged_in_client.post(
        reverse("pricing:decide", args=[same.id]), {"decision": "accept", "item_id": item.id}
    )

    assert WARNING not in response.content.decode()
    assert re.search(r"Aceito", response.content.decode())
