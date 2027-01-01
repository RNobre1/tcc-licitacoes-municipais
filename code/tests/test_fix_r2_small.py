"""Review round 2, item 7: small defects of the unit and quantity filter, of the unit block and of
the words field of the screening."""

import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.urls import reverse

from pricing.models import ScreeningDecision, ScreeningDecisionEvent
from pricing.screening_audit import change_screening_decision
from pricing.screening_filters import ScreeningFilters, read_filters
from tests.test_fix_r2_unit_confirmations import _world

ROOT = Path(__file__).resolve().parents[1]
CONFIRMED = "unidade equivalente confirmada"


# ---- 7a and 7b: the quantity range


def test_an_inverted_quantity_range_says_it_is_the_quantity():
    _filters, _price_problem, quantity_problem = read_filters({"qty_min": "20", "qty_max": "5"})

    assert quantity_problem == "a menor quantidade é maior que a maior"


def test_an_inverted_price_range_keeps_its_own_message():
    _filters, price_problem, _quantity_problem = read_filters({"price_min": "20", "price_max": "5"})

    assert price_problem == "o menor preço é maior que o maior"


def test_a_quantity_not_informed_is_outside_any_quantity_range():
    filters = ScreeningFilters(qty_max=Decimal("20"))

    assert filters.keeps_unit_and_quantity("UN", Decimal("0"), "CAT:PCT") is False
    assert filters.keeps_unit_and_quantity("UN", Decimal("5"), "CAT:PCT") is True


# ---- 7c: a blank justification keeps the form open and says why


@pytest.mark.django_db
def test_a_blank_justification_answers_with_the_form_open_and_the_reason(
    logged_in_client, django_user_model
):
    user, _proc, item = _world(django_user_model, [("CAT:PCT", "10.00"), ("UN", "20.00")])
    other = ScreeningDecision.objects.get(item=item, equivalent_to_unit__gt="")
    change_screening_decision(
        item=item,
        candidate_id=other.candidate_id,
        action=ScreeningDecisionEvent.Action.WITHDRAW_UNIT,
        decided_by=user,
    )

    response = logged_in_client.post(
        reverse("pricing:unit_equivalence", args=[item.id, other.candidate_id]),
        {"action": "confirm_unit", "justification": "   "},
    )

    html = response.content.decode()
    assert response.status_code == 200
    assert "Escreva por que é equivalente." in html
    assert f'id="candidate-{other.candidate_id}-unit-justification"' in html
    assert response["HX-Retarget"] == f"#candidate-{other.candidate_id}-unit-row"
    assert response["HX-Reswap"] == "outerHTML"
    assert CONFIRMED not in html


# ---- 7e: focus after the unit actions


@pytest.mark.django_db
def test_after_confirming_the_focus_goes_to_desfazer(logged_in_client, django_user_model):
    user, _proc, item = _world(django_user_model, [("CAT:PCT", "10.00"), ("UN", "20.00")])
    other = ScreeningDecision.objects.get(item=item, equivalent_to_unit__gt="")
    change_screening_decision(
        item=item,
        candidate_id=other.candidate_id,
        action=ScreeningDecisionEvent.Action.WITHDRAW_UNIT,
        decided_by=user,
    )

    response = logged_in_client.post(
        reverse("pricing:unit_equivalence", args=[item.id, other.candidate_id]),
        {"action": "confirm_unit", "justification": "Mesma embalagem."},
    )

    html = response.content.decode()
    button = re.search(r"<button[^>]*data-focus-on-settle[^>]*>", html)
    assert button is not None
    assert f'id="candidate-{other.candidate_id}-unit-withdraw"' in button.group(0)
    assert html.count("data-focus-on-settle") == 1


@pytest.mark.django_db
def test_after_undo_the_focus_goes_to_the_warning_block(logged_in_client, django_user_model):
    _user, _proc, item = _world(django_user_model, [("CAT:PCT", "10.00"), ("UN", "20.00")])
    other = ScreeningDecision.objects.get(item=item, equivalent_to_unit__gt="")

    response = logged_in_client.post(
        reverse("pricing:unit_equivalence", args=[item.id, other.candidate_id]),
        {"action": "withdraw_unit"},
    )

    assert "data-unit-focus" in response.content.decode()
    assert "data-focus-on-settle" not in response.content.decode()


# ---- 7d: the words field, cut between its lines at once


def test_the_words_field_cuts_its_third_line_and_is_fitted_on_load():
    css = (ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")
    rule = re.search(r"\.band-screening \.band-search textarea\s*\{([^}]*)\}", css).group(1)
    script = (ROOT / "static" / "js" / "screening_band.js").read_text(encoding="utf-8")

    assert re.search(r"padding-bottom:\s*0\b", rule)
    assert re.search(r"border-bottom:\s*1px solid var\(--sheet\)", rule)
    assert script.count("fitWords(query);") >= 2, "the field must be fitted on load too"
