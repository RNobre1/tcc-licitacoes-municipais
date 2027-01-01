"""Review round 2, item 5: a confirmed price repainted out of band keeps its label and its
"Desfazer", after another price is rejected or the method of the item changes."""

import re

import pytest
from django.urls import reverse

from tests.test_fix_r2_unit_confirmations import _world

pytestmark = pytest.mark.django_db

CONFIRMED = "unidade equivalente confirmada"


def _slot(body: str, candidate_id: int) -> str:
    """The out-of-band chunk that repaints the accept slot of one price, without its template."""
    for part in body.split("<template>"):
        if f'id="candidate-{candidate_id}-accept"' in part:
            return part.split("</template>")[0]
    raise AssertionError(f"no accept slot of price {candidate_id} in the answer")


def _confirmed_price_id(item):
    from pricing.models import ScreeningDecision

    return ScreeningDecision.objects.get(
        item=item, decision=ScreeningDecision.Decision.ACCEPT, equivalent_to_unit__gt=""
    ).candidate_id


def test_rejecting_another_price_keeps_the_confirmed_label_and_desfazer(
    logged_in_client, django_user_model
):
    _user, _proc, item = _world(
        django_user_model, [("UN", "10.00"), ("CAT:PCT", "20.00"), ("CAT:PCT", "30.00")]
    )
    confirmed = _confirmed_price_id(item)
    other = item.screening_decisions.exclude(candidate_id=confirmed).first().candidate_id

    response = logged_in_client.post(
        reverse("pricing:decide", args=[other]), {"item_id": item.id, "decision": "reject"}
    )

    chunk = _slot(response.content.decode(), confirmed)
    assert CONFIRMED in chunk
    assert "unit-withdraw" in chunk


def test_changing_the_method_keeps_the_confirmed_label_and_desfazer(
    logged_in_client, django_user_model
):
    _user, _proc, item = _world(
        django_user_model, [("UN", "10.00"), ("CAT:PCT", "20.00"), ("CAT:PCT", "30.00")]
    )
    confirmed = _confirmed_price_id(item)

    response = logged_in_client.post(
        reverse("pricing:item_method", args=[item.id]),
        {"estimation_method": "median", "method_justification": "Mediana pela dispersão."},
    )

    assert response.status_code == 200
    chunk = _slot(response.content.decode(), confirmed)
    assert CONFIRMED in chunk
    assert "unit-withdraw" in chunk
    assert re.search(r"Desfazer", chunk)
