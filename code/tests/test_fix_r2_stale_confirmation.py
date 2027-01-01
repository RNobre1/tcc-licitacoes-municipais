"""Review round 2, item 4: the memo (and so the quotation map) carries a unit confirmation only
when it is the reason why the price counts."""

import pytest

from pricing import views
from pricing.models import PriceSurvey
from procurement.models import RequestedItem
from tests.test_fix_r2_unit_confirmations import _world

pytestmark = pytest.mark.django_db


def _memo(proc, item):
    summary = views.summarize_procurement_estimation(
        proc, price_survey=PriceSurvey.objects.get(procurement=proc)
    )
    return summary.item_summaries[item.id].calculation_memo


def test_a_confirmation_that_no_longer_applies_is_not_in_the_memo(django_user_model):
    # The item moves from CAT:PCT to UN: the price confirmed in UN now matches by itself.
    _user, proc, item = _world(
        django_user_model, [("UN", "10.00"), ("UN", "20.00"), ("CAT:PCT", "30.00")]
    )
    RequestedItem.objects.filter(pk=item.pk).update(unit="UN")
    item.refresh_from_db()

    memo = _memo(proc, item)

    assert len(memo.entries) == 2
    assert all(entry.equivalent_unit is None for entry in memo.entries)
    assert all(entry.unit_justification is None for entry in memo.entries)


def test_a_confirmation_that_applies_is_in_the_memo_with_its_justification(django_user_model):
    _user, proc, item = _world(
        django_user_model, [("CAT:PCT", "10.00"), ("CAT:PCT", "20.00"), ("UN", "30.00")]
    )

    memo = _memo(proc, item)

    confirmed = [entry for entry in memo.entries if entry.equivalent_unit is not None]
    assert len(confirmed) == 1
    # The unit the item had when the operator confirmed it: the unit of the item now.
    assert confirmed[0].equivalent_unit == "CAT:PCT"
    assert confirmed[0].unit_justification == "Mesma embalagem XYZ."
