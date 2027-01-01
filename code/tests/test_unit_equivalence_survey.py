"""A confirmed unit counts on the process page, at the close and in the
"a pesquisa mudou" notice, exactly as it counts on the screen."""

from decimal import Decimal

import pytest
from django.urls import reverse
from quotation_map_factories import create_public_item_with_records, results_payload

from ingestion.units import pricing_units_match
from pricing import issuance
from pricing.models import PriceSurvey, ScreeningDecisionEvent
from pricing.screening_audit import change_screening_decision
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

CHANGED = "A pesquisa mudou depois da versão"


def _world(django_user_model, units_and_prices, item_unit="CAT:PCT"):
    """A survey with one item; every price accepted, and confirmed when its unit differs."""
    user = django_user_model.objects.create_user(username="servidora-r2-um", password="x" * 14)
    proc = Procurement.objects.create(title="Processo sintético da revisão 2")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel",
        description="A4 branco",
        quantity=Decimal("10"),
        unit=item_unit,
    )
    PriceSurvey.record_started(proc)
    PriceSurvey.record(proc, estimation_method="mean", methodology_justification="Média.")
    for index, (unit, price) in enumerate(units_and_prices, start=1):
        cnpj = f"7800000{index:07d}"
        public_item = create_public_item_with_records(
            cnpj=cnpj,
            purchase_sequence=800 + index,
            awarded_price=Decimal(price),
            results_payload=results_payload(cnpj, 800 + index, price),
        )
        public_item.unit = unit
        public_item.unit_normalized = unit
        public_item.save()
        change_screening_decision(
            item=item,
            candidate_id=public_item.pk,
            action=ScreeningDecisionEvent.Action.ACCEPT,
            decided_by=user,
        )
        if not pricing_units_match(unit, item_unit):
            change_screening_decision(
                item=item,
                candidate_id=public_item.pk,
                action=ScreeningDecisionEvent.Action.CONFIRM_UNIT,
                decided_by=user,
                justification="Mesma embalagem XYZ.",
            )
    return user, proc, item


def test_the_process_page_counts_three_confirmed_prices(logged_in_client, django_user_model):
    _user, proc, item = _world(
        django_user_model, [("UN", "10.00"), ("UN", "20.00"), ("UN", "30.00")]
    )

    response = logged_in_client.get(reverse("procurement:detail", args=[proc.id]))

    summary = response.context["item_summaries"][item.id]
    assert summary.price_count == 3
    assert summary.estimated_value == Decimal("20.00")


def test_the_close_accepts_three_prices_when_one_is_confirmed(logged_in_client, django_user_model):
    # Two in the unit of the item, one confirmed: three prices, no sample justification needed.
    _user, proc, _item = _world(
        django_user_model, [("CAT:PCT", "10.00"), ("CAT:PCT", "20.00"), ("UN", "30.00")]
    )

    response = logged_in_client.post(reverse("pricing:close_survey", args=[proc.id]), {})

    assert response.status_code == 302
    assert PriceSurvey.objects.get(procurement=proc).closed_at is not None


def test_the_close_accepts_three_prices_when_all_three_are_confirmed(
    logged_in_client, django_user_model
):
    _user, proc, _item = _world(
        django_user_model, [("UN", "10.00"), ("UN", "20.00"), ("UN", "30.00")]
    )

    response = logged_in_client.post(reverse("pricing:close_survey", args=[proc.id]), {})

    assert response.status_code == 302
    assert PriceSurvey.objects.get(procurement=proc).closed_at is not None


def test_no_changed_notice_right_after_issuing_with_a_confirmed_price(
    logged_in_client, django_user_model
):
    # Three in the unit of the item and one confirmed: the map must be the survey as it is.
    user, proc, _item = _world(
        django_user_model,
        [("CAT:PCT", "10.00"), ("CAT:PCT", "20.00"), ("CAT:PCT", "30.00"), ("UN", "40.00")],
    )
    logged_in_client.post(reverse("pricing:close_survey", args=[proc.id]), {})
    issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible="Responsável Fictício",
        render_pdf=lambda document: b"%PDF-1.7 probe",
    )

    response = logged_in_client.get(reverse("procurement:detail", args=[proc.id]))

    assert CHANGED not in response.content.decode()


def test_a_refused_close_shows_the_reasons_and_closes_nothing(logged_in_client, django_user_model):
    # Two prices in the unit of the item and one confirmed, but the operator gave no sample
    # justification for a survey with fewer than three prices left: the page says why.
    _user, proc, _item = _world(django_user_model, [("CAT:PCT", "10.00"), ("CAT:PCT", "20.00")])

    response = logged_in_client.post(reverse("pricing:close_survey", args=[proc.id]), {})

    assert response.status_code == 400
    assert "A pesquisa não foi encerrada" in response.content.decode()
    assert PriceSurvey.objects.get(procurement=proc).closed_at is None
