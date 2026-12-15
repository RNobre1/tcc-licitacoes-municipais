from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest
from django.conf import settings
from django.urls import reverse

from pricing import views as pricing_views

pytestmark = pytest.mark.django_db


class _ExternalAssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "script" and attr_map.get("src"):
            self.urls.append(attr_map["src"])
        elif tag == "link" and attr_map.get("href"):
            self.urls.append(attr_map["href"])


def test_screening_sets_same_origin_referrer_policy_and_loads_no_external_assets(
    logged_in_client, demo_procurements, monkeypatch
):
    assert settings.is_overridden("SECURE_REFERRER_POLICY")
    assert settings.SECURE_REFERRER_POLICY == "same-origin"

    monkeypatch.setattr(pricing_views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    response = logged_in_client.get(
        reverse("pricing:screening", args=[1]),
        {"expected_price": "7.331,42"},
    )
    assert response.status_code == 200
    assert response.headers.get("Referrer-Policy") == "same-origin"

    parser = _ExternalAssetParser()
    parser.feed(response.content.decode("utf-8"))
    assert parser.urls

    for url in parser.urls:
        parsed = urlsplit(url)
        is_relative = parsed.scheme == "" and parsed.netloc == "" and not url.startswith("//")
        assert is_relative or url.startswith(settings.STATIC_URL), (
            f"External asset URL not allowed: {url!r}"
        )
