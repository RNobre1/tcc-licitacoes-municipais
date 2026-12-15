import pytest
from django.urls import reverse

from pricing import demo_data
from pricing import views as pricing_views
from procurement.demo_data import list_procurements

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fake_pricing_backends(monkeypatch):
    def _fake_search(query, date_window, limit=20):
        for proc in list_procurements():
            for item in proc.items:
                if item.description == query:
                    return demo_data.candidates_for(item.id)
        return []

    monkeypatch.setattr(pricing_views, "search_function", _fake_search)
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)


def _assert_never_cached(response):
    cache_control = response.headers.get("Cache-Control", "").lower()
    assert "no-store" in cache_control
    assert "private" in cache_control


def test_sensitive_pages_and_actions_forbid_caching(
    anonymous_client, logged_in_client, demo_procurements
):
    login_resp = anonymous_client.get(reverse("login"))
    assert login_resp.status_code == 200
    _assert_never_cached(login_resp)

    screening_resp = logged_in_client.get(
        reverse("pricing:screening", args=[1]),
        {"expected_price": "7.331,42"},
    )
    assert screening_resp.status_code == 200
    _assert_never_cached(screening_resp)

    decide_resp = logged_in_client.post(
        reverse("pricing:decide", args=[1]),
        {"decision": "accept", "expected_price": "7.331,42"},
    )
    assert decide_resp.status_code == 200
    _assert_never_cached(decide_resp)
