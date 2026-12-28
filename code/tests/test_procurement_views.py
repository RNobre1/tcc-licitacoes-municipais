import re
from html import escape

import pytest
from django.core.management import call_command
from django.urls import reverse

from procurement import demo_data, repository

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _load_demo_procurements():
    call_command("load_demo_procurements")


def test_procurement_list_view_returns_200_and_provides_procurements_in_context(
    client,
):
    url = reverse("procurement:list")
    response = client.get(url)

    assert response.status_code == 200
    assert response.context["procurements"] == repository.list_procurements()


def test_procurement_detail_view_returns_200_and_provides_procurement_in_context(client):
    url = reverse("procurement:detail", args=[1])
    response = client.get(url)

    assert response.status_code == 200
    assert response.context["procurement"] == repository.get_procurement(1)


def test_procurement_detail_view_returns_404_for_invalid_procurement_id(client):
    url = reverse("procurement:detail", args=[999])
    response = client.get(url)

    assert response.status_code == 404


def test_procurement_list_is_served_at_the_contract_path(client):
    assert reverse("procurement:list") == "/procurements/"
    assert client.get("/procurements/").status_code == 200


def test_procurement_list_renders_its_template_with_every_procurement_linked_to_its_detail(client):
    response = client.get("/procurements/")
    html = response.content.decode()

    assert "procurement/procurement_list.html" in [t.name for t in response.templates]
    procurements = repository.list_procurements()
    assert len(procurements) == len(demo_data.list_procurements())
    for procurement in procurements:
        assert f'href="/procurements/{procurement.id}/"' in html
        assert escape(procurement.title) in html


def test_procurement_detail_view_serves_every_procurement_at_its_contract_path(client):
    procurements = repository.list_procurements()
    assert len(procurements) >= 1
    for procurement in procurements:
        response = client.get(f"/procurements/{procurement.id}/")

        assert response.status_code == 200, procurement.id
        assert response.context["procurement"] == procurement


def test_procurement_detail_view_renders_its_template_with_the_title_and_every_item(client):
    for procurement in repository.list_procurements():
        response = client.get(f"/procurements/{procurement.id}/")
        html = response.content.decode()

        assert "procurement/procurement_detail.html" in [t.name for t in response.templates]
        assert f"<h1>{escape(procurement.title)}</h1>" in html
        for item in procurement.items:
            assert f'title="{escape(item.description)}"' in html


def test_procurement_detail_view_renders_screening_link_for_every_item(client):
    procurement = repository.get_procurement(1)
    assert procurement is not None
    response = client.get(reverse("procurement:detail", args=[procurement.id]))
    html = response.content.decode()

    assert '<th scope="col">Preços</th>' not in html
    for item in procurement.items:
        screening_url = reverse("pricing:screening", args=[item.id])
        assert re.search(
            rf'<a\s+[^>]*href="{re.escape(screening_url)}"[^>]*>\s*Escolher preços\s*</a>',
            html,
        )
