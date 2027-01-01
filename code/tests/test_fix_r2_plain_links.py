"""Review round 2, item 2: a link that means "plain search" carries fresh=1, so it is not sent
back to the last words of the item; the link of the process page stays bare, since it resumes."""

from urllib.parse import parse_qs, urlsplit

import pytest
from django.urls import reverse

from pricing import views
from tests.test_screening_resume import (
    ITEM_QUERY,
    RESUMED_NOTICE,
    _make_item,
    _make_public_item,
    _screen_url,
    _serve,
)

pytestmark = pytest.mark.django_db


def _reset_link(html: str) -> str:
    import re

    match = re.search(r'query-reset-link">\s*<a href="([^"]+)"', html)
    assert match is not None, "no link back to the item text"
    return match.group(1).replace("&amp;", "&")


def test_back_to_the_item_text_does_what_it_says(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    typed = logged_in_client.get(_screen_url(item), {"query": "outra coisa"})
    link = _reset_link(typed.content.decode())

    response = logged_in_client.get(link)

    assert response.status_code == 200, response.get("Location")
    assert RESUMED_NOTICE not in response.content.decode()
    assert response.context["current_query"] == ITEM_QUERY
    assert response.context["is_item_text"] is True


def test_back_to_the_item_text_keeps_the_price_and_drops_the_words(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    typed = logged_in_client.get(
        _screen_url(item), {"query": "outra coisa", "expected_price": "20"}
    )
    link = _reset_link(typed.content.decode())

    response = logged_in_client.get(link)

    assert response.status_code == 200
    assert response.context["is_item_text"] is True
    assert response.context["expected_price"] is not None


def test_the_plain_page_link_of_a_later_page_carries_fresh(monkeypatch):
    item = _make_item()
    url = views._build_screening_url(item.id, page=1)

    assert parse_qs(urlsplit(url).query) == {"fresh": ["1"]}


def test_the_process_page_link_stays_bare(logged_in_client, monkeypatch):
    item = _make_item()
    response = logged_in_client.get(reverse("procurement:detail", args=[item.procurement_id]))

    assert f'href="{reverse("pricing:screening", args=[item.id])}"' in response.content.decode()
