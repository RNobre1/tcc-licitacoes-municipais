import re
from dataclasses import replace

import pytest
from django.urls import reverse

from pricing import views
from pricing.models import ScreeningDecisionEvent, ScreeningPresentation
from pricing.screening_audit import change_screening_decision
from tests.test_out_of_list_accepted import _make_item
from tests.test_screening_pagination_and_filter import _make_candidates, _stub_corpus

pytestmark = pytest.mark.django_db

DIVIDER = "Daqui para baixo, menos parecidos com o pedido. Confira a descrição."
DIVIDER_ROW = f'<tr class="band-divider"><td colspan="5">{DIVIDER}</td></tr>'


@pytest.fixture
def item():
    return _make_item()


@pytest.fixture
def pool(monkeypatch):
    """The candidates the search returns, in the order given; the test fills the list."""
    found: list = []

    def fake_search(**call):
        return found[: call["limit"]]

    monkeypatch.setattr(views, "search_function", fake_search)
    _stub_corpus(monkeypatch)
    return found


def _candidates(item, similarities, start_id=60000):
    base = _make_candidates(len(similarities), start_id=start_id, item_id=item.id)
    return [replace(c, similarity=s) for c, s in zip(base, similarities, strict=True)]


def _shown_ids(html: str) -> list[int]:
    return [int(m) for m in re.findall(r'<tr id="candidate-(\d+)">', html)]


def _divider_index(html: str) -> int:
    return html.index(DIVIDER_ROW)


def _page(client, item, **params):
    return client.get(reverse("pricing:screening", args=[item.id]), params).content.decode()


def test_the_line_comes_before_the_first_low_candidate(client, item, pool):
    pool.extend(_candidates(item, [0.92, 0.85, 0.70, 0.40, 0.30]))

    html = _page(client, item)

    assert html.count(DIVIDER_ROW) == 1
    ids = _shown_ids(html)
    assert _divider_index(html) < html.index(f'<tr id="candidate-{ids[3]}">')
    assert _divider_index(html) > html.index(f'<tr id="candidate-{ids[2]}">')


def test_a_page_that_is_all_low_has_the_line_at_its_top(client, item, pool):
    pool.extend(_candidates(item, [0.4, 0.35, 0.3]))

    html = _page(client, item)

    assert html.count(DIVIDER_ROW) == 1
    assert _divider_index(html) < html.index(f'<tr id="candidate-{_shown_ids(html)[0]}">')


def test_no_low_candidate_no_line(client, item, pool):
    pool.extend(_candidates(item, [0.9, 0.7]))

    assert DIVIDER not in _page(client, item)


def test_the_band_is_the_one_of_the_ranking_at_its_boundary(client, item, pool):
    pool.extend(_candidates(item, [0.60, 0.59]))

    html = _page(client, item)

    ids = _shown_ids(html)
    assert html.count(DIVIDER_ROW) == 1
    assert _divider_index(html) > html.index(f'<tr id="candidate-{ids[0]}">')
    assert _divider_index(html) < html.index(f'<tr id="candidate-{ids[1]}">')


def test_each_page_has_its_own_line(client, item, pool):
    pool.extend(_candidates(item, [0.9] * 15 + [0.3] * 25))

    first = _page(client, item)
    second = _page(client, item, page=2)

    assert first.count(DIVIDER_ROW) == 1
    assert second.count(DIVIDER_ROW) == 1
    assert _divider_index(second) < html_index_of_first_row(second)


def html_index_of_first_row(html: str) -> int:
    return html.index(f'<tr id="candidate-{_shown_ids(html)[0]}">')


def test_the_order_the_positions_and_the_record_do_not_change(
    client, django_user_model, item, pool
):
    client.force_login(django_user_model.objects.create_user("servidora-faixa-baixa", password="x"))
    pool.extend(_candidates(item, [0.92, 0.85, 0.40, 0.30]))

    html = _page(client, item)

    shown = _shown_ids(html)
    row = ScreeningPresentation.objects.filter(item=item).order_by("-id").first()
    assert [c["candidate_id"] for c in row.candidates] == shown
    assert [c["position"] for c in row.candidates] == list(range(1, len(shown) + 1))
    assert DIVIDER not in str(row.candidates)


def test_the_line_stays_when_a_price_is_accepted_or_discarded(
    client, django_user_model, item, pool
):
    user = django_user_model.objects.create_user("servidora-linha", password="x")
    client.force_login(user)
    pool.extend(_candidates(item, [0.92, 0.40, 0.30]))
    before = _page(client, item)
    low = _shown_ids(before)[1]
    position = _divider_index(before) - before.index(f'<tr id="candidate-{low}">')

    change_screening_decision(
        item=item, candidate_id=low, action=ScreeningDecisionEvent.Action.ACCEPT, decided_by=user
    )
    after_accept = _page(client, item)
    change_screening_decision(
        item=item, candidate_id=low, action=ScreeningDecisionEvent.Action.REJECT, decided_by=user
    )
    after_reject = _page(client, item)

    for html in (after_accept, after_reject):
        assert html.count(DIVIDER_ROW) == 1
        assert _shown_ids(html) == _shown_ids(before)
        assert _divider_index(html) - html.index(f'<tr id="candidate-{low}">') == position
