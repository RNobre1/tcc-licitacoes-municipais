import datetime
from decimal import Decimal
from html.parser import HTMLParser

import pytest
from django.urls import reverse

from ingestion.models import PublicItem
from pricing import views as pricing_views
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db

XSS_PAYLOADS = [
    '"><script>alert(1)</script>',
    '" autofocus onfocus=alert(1) x="',
]


class _AttributeAndScriptInspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.event_attrs: list[tuple[str, str]] = []
        self._in_script = False
        self.script_bodies: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            self._in_script = True
        for name, _value in attrs:
            lowered = name.lower()
            if lowered == "onfocus" or lowered.startswith("on"):
                self.event_attrs.append((tag, lowered))

    def handle_endtag(self, tag):
        if tag.lower() == "script":
            self._in_script = False

    def handle_data(self, data):
        if self._in_script:
            self.script_bodies.append(data)


def _assert_no_unescaped_xss(html: str, *, page: str) -> None:
    assert "<script>alert" not in html.lower(), f"Unescaped <script>alert on {page}"
    inspector = _AttributeAndScriptInspector()
    inspector.feed(html)
    inspector.close()
    assert not inspector.event_attrs, (
        f"Unescaped event handler attributes on {page}: {inspector.event_attrs}"
    )
    for body in inspector.script_bodies:
        assert "alert" not in body.lower(), f"Unexpected alert inside <script> on {page}"


@pytest.mark.parametrize("payload", XSS_PAYLOADS)
def test_user_and_query_inputs_are_escaped_across_all_procurement_and_pricing_pages(
    client, monkeypatch, payload
):
    create_resp = client.post(reverse("procurement:create"), {"title": payload})
    assert create_resp.status_code == 302
    procurement = Procurement.objects.get()

    add_item_resp = client.post(
        reverse("procurement:detail", args=[procurement.id]),
        {
            "short_description": payload,
            "description": payload,
            "quantity": "10",
            "unit": "CAT:PCT",
            "requesting_department": payload,
        },
    )
    assert add_item_resp.status_code == 302
    item = RequestedItem.objects.get(procurement=procurement)

    pi = PublicItem.objects.create(
        id=9501,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=95,
        item_number=1,
        description="Papel sulfite A4 candidato",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal("26.50"),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )

    monkeypatch.setattr(
        pricing_views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.92)],
    )
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    pages = [
        ("procurement:list", client.get(reverse("procurement:list"))),
        ("procurement:detail", client.get(reverse("procurement:detail", args=[procurement.id]))),
        ("procurement:item_edit", client.get(reverse("procurement:item_edit", args=[item.id]))),
        ("procurement:item_delete", client.get(reverse("procurement:item_delete", args=[item.id]))),
        (
            "pricing:screening (default)",
            client.get(
                reverse("pricing:screening", args=[item.id]),
                {"expected_price": payload},
            ),
        ),
        (
            "pricing:screening (rewritten)",
            client.get(
                reverse("pricing:screening", args=[item.id]),
                {"query": f"q {payload}", "expected_price": payload},
            ),
        ),
        (
            "pricing:decide",
            client.post(
                reverse("pricing:decide", args=[pi.id]),
                {
                    "decision": "accept",
                    "item_id": item.id,
                    "query": f"q {payload}",
                    "expected_price": payload,
                },
            ),
        ),
    ]

    for page_name, response in pages:
        assert response.status_code == 200, f"{page_name} returned {response.status_code}"
        _assert_no_unescaped_xss(response.content.decode("utf-8"), page=page_name)


@pytest.mark.parametrize(
    "payload,expected_text",
    [
        ("<script>alert(1)</script>Grampeador <b>30</b> folhas", "alert(1) Grampeador 30 folhas"),
        ("&lt;script&gt;alert(1)&lt;/script&gt;", "&lt;script&gt;alert(1)&lt;/script&gt;"),
        ("<img src=x onerror=alert(1)>", "—"),
        ('"><script>alert(1)</script>', "&quot;&gt; alert(1)"),
        ('" autofocus onfocus=alert(1) x="', "&quot; autofocus onfocus=alert(1) x=&quot;"),
        (
            "<a " * 400 + "&lt;script&gt;alert(1)&lt;/script&gt;",
            " ".join(["a"] * 400) + " &lt;script&gt;alert(1)&lt;/script&gt;",
        ),
    ],
)
def test_candidate_description_with_html_and_xss_payloads_is_stripped_and_autoescaped(
    client, monkeypatch, payload, expected_text
):
    procurement = Procurement.objects.create(title="Processo XSS candidato")
    item = RequestedItem.objects.create(
        procurement=procurement,
        short_description="Grampeador",
        description="Grampeador de mesa",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    pi = PublicItem.objects.create(
        id=9502,
        cnpj="00000000000008",
        year=2026,
        purchase_sequence=96,
        item_number=1,
        description=payload,
        unit="unidade",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal("26.50"),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000008",
        state="PA",
        modality=6,
        item_kind="product",
    )

    monkeypatch.setattr(
        pricing_views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.92)],
    )
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    response = client.get(reverse("pricing:screening", args=[item.id]))
    assert response.status_code == 200
    html = response.content.decode("utf-8")

    _assert_no_unescaped_xss(html, page="pricing:screening candidate description")
    assert f'<div class="cand-desc">{expected_text}</div>' in html

    # Stored description in DB is never mutated by display cleanup.
    pi.refresh_from_db()
    assert pi.description == payload
