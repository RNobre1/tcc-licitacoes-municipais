"""Joining the same item asked by several departments (RF03): one row, with the sum of all."""

import json
import re
import threading
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client
from django.urls import reverse
from quotation_map_factories import closed_procurement
from spreadsheet_files import xlsx

from pricing import canonical_form, issuance, quotation_map_pdf, views
from pricing.models import ScreeningDecision
from procurement import repository
from procurement.consolidation import find_joinable_groups
from procurement.models import DepartmentQuantity, Procurement, RequestedItem

pytestmark = pytest.mark.django_db

EDUCATION, HEALTH, WORKS = "Secretaria de Educação", "Secretaria de Saúde", "Secretaria de Obras"


@pytest.fixture
def procurement():
    return Procurement.objects.create(title="Processo fictício de várias secretarias")


def _add(procurement, quantity, department, **changes) -> RequestedItem:
    values = {
        "short_description": "Papel sulfite A4",
        "description": "Papel sulfite A4, branco, 75 g/m², resma com 500 folhas",
        "unit": "CAT:RES",
        **changes,
    }
    return RequestedItem.objects.create(
        procurement=procurement,
        quantity=Decimal(quantity),
        requesting_department=department,
        **values,
    )


def _accept_price(item, candidate_id=1):
    ScreeningDecision.objects.create(
        item=item, recorded_item_id=item.id, candidate_id=candidate_id, decision="accept"
    )


def _shares(item) -> list[tuple[str, Decimal]]:
    return [(share.department, share.quantity) for share in item.department_quantities.all()]


def _keys(client, procurement) -> list[str]:
    """What the page sends for each group, as it is on the screen now."""
    url = reverse("procurement:item_consolidation", args=[procurement.id])
    page = client.get(url, follow=True).content.decode()
    return re.findall(r'name="group" value="([^"]+)" checked', page)


def _post(client, procurement, keys):
    url = reverse("procurement:item_consolidation", args=[procurement.id])
    return client.post(url, {"group": keys})


def _join(client, procurement, *items):
    """Open the page and join the groups that start with these items."""
    firsts = {str(item.id) for item in items}
    keys = [key for key in _keys(client, procurement) if key.split("-")[0] in firsts]
    return _post(client, procurement, keys)


# What can be joined


def test_the_same_item_of_two_departments_can_be_joined(procurement):
    first = _add(procurement, "120", EDUCATION)
    second = _add(procurement, "50", HEALTH)

    (group,) = find_joinable_groups(procurement)

    assert [item.id for item in group.items] == [first.id, second.id]
    assert group.total == Decimal("170")
    assert group.shares == ((EDUCATION, Decimal("120")), (HEALTH, Decimal("50")))


@pytest.mark.parametrize(
    "changes",
    [
        {"description": "  PAPEL sulfite a4,  branco, 75 g/m², resma com 500 folhas. "},
        {"short_description": "papel  sulfite A4"},
    ],
)
def test_case_spaces_and_the_final_dot_do_not_keep_an_item_apart(procurement, changes):
    _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH, **changes)

    assert len(find_joinable_groups(procurement)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"unit": "CAT:CX"},
        {"description": "Papel sulfite A4, branco, 90 g/m², resma com 500 folhas"},
        {"short_description": "Papel reciclado A4"},
    ],
)
def test_another_unit_name_or_specification_is_another_item(procurement, changes):
    _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH, **changes)

    assert find_joinable_groups(procurement) == []


@pytest.mark.parametrize("department", [EDUCATION, " secretaria de  educação "])
def test_a_repeated_row_of_one_department_is_not_a_sum_to_make(procurement, department):
    """Two equal rows of one department are more likely a mistake than two demands."""
    _add(procurement, "120", EDUCATION)
    _add(procurement, "120", department)

    assert find_joinable_groups(procurement) == []


def test_rows_of_one_department_add_up_inside_a_group(procurement):
    _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    _add(procurement, "30", EDUCATION)

    (group,) = find_joinable_groups(procurement)

    assert group.shares == ((EDUCATION, Decimal("150")), (HEALTH, Decimal("50")))


def test_an_item_without_a_department_joins_and_says_so(procurement):
    _add(procurement, "120", EDUCATION)
    _add(procurement, "50", "")

    (group,) = find_joinable_groups(procurement)

    assert group.shares == ((EDUCATION, Decimal("120")), ("", Decimal("50")))


# Joining


def test_joining_leaves_one_row_with_the_sum_and_the_quantity_of_each_department(
    client, procurement
):
    first = _add(procurement, "120.5", EDUCATION)
    pen = _add(procurement, "20", EDUCATION, short_description="Caneta", description="Caneta azul")
    _add(procurement, "50", HEALTH)
    _add(procurement, "30", WORKS)

    response = _join(client, procurement, first)

    assert response.status_code == 302
    assert response.url == reverse("procurement:detail", args=[procurement.id]) + "#items"
    assert list(procurement.requested_items.all()) == [first, pen]
    first.refresh_from_db()
    assert first.quantity == Decimal("200.5")
    assert first.requesting_department == ""
    assert _shares(first) == [
        (EDUCATION, Decimal("120.5")),
        (HEALTH, Decimal("50")),
        (WORKS, Decimal("30")),
    ]
    assert find_joinable_groups(procurement) == []


def test_only_the_marked_groups_are_joined(client, procurement):
    paper = _add(procurement, "120", EDUCATION)
    pen = {"short_description": "Caneta", "description": "Caneta azul", "unit": "CAT:CX"}
    _add(procurement, "20", EDUCATION, **pen)
    _add(procurement, "50", HEALTH)
    _add(procurement, "12", HEALTH, **pen)

    _join(client, procurement, paper)

    assert procurement.requested_items.count() == 3
    assert len(find_joinable_groups(procurement)) == 1


def test_a_later_list_joins_an_item_that_was_already_joined(client, procurement):
    first = _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    _join(client, procurement, first)
    _add(procurement, "30", WORKS)
    _add(procurement, "10", HEALTH)

    _join(client, procurement, first)

    first.refresh_from_db()
    assert first.quantity == Decimal("210")
    assert _shares(first) == [
        (EDUCATION, Decimal("120")),
        (HEALTH, Decimal("60")),
        (WORKS, Decimal("30")),
    ]
    assert DepartmentQuantity.objects.count() == 3


def test_the_row_that_already_has_prices_is_the_one_that_stays(client, procurement):
    first = _add(procurement, "120", EDUCATION)
    priced = _add(procurement, "50", HEALTH)
    _accept_price(priced)

    _join(client, procurement, first)

    assert list(procurement.requested_items.all()) == [priced]
    priced.refresh_from_db()
    assert priced.quantity == Decimal("170")
    assert ScreeningDecision.objects.get().item == priced


def test_two_rows_with_prices_are_not_joined_and_the_page_says_why(client, procurement):
    first = _add(procurement, "120", EDUCATION)
    second = _add(procurement, "50", HEALTH)
    _accept_price(first)
    _accept_price(second)

    page = client.get(
        reverse("procurement:item_consolidation", args=[procurement.id])
    ).content.decode()
    _join(client, procurement, first)

    assert "Os itens 1 e 2 já têm preços escolhidos" in page
    assert 'name="group"' not in page
    assert procurement.requested_items.count() == 2


def test_nothing_is_joined_when_no_group_is_marked(client, procurement):
    _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)

    response = _join(client, procurement)

    assert response.status_code == 200
    assert "Marque pelo menos um item" in response.content.decode()
    assert procurement.requested_items.count() == 2


def test_a_demonstration_is_never_changed(client, procurement):
    first = _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    Procurement.objects.filter(pk=procurement.pk).update(is_demo=True)

    response = _join(client, procurement, first)

    assert response.status_code == 403
    assert procurement.requested_items.count() == 2


def test_a_row_that_arrived_after_the_page_was_opened_is_not_joined_unseen(client, procurement):
    _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    keys = _keys(client, procurement)
    _add(procurement, "1000", WORKS)

    response = _post(client, procurement, keys)

    assert response.status_code == 200
    assert "Os itens mudaram enquanto você conferia" in response.content.decode()
    assert procurement.requested_items.count() == 3


def test_a_quantity_changed_after_the_page_was_opened_is_not_joined_unseen(client, procurement):
    first = _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    keys = _keys(client, procurement)
    RequestedItem.objects.filter(pk=first.pk).update(quantity=Decimal("999"))

    assert _post(client, procurement, keys).status_code == 200
    assert procurement.requested_items.count() == 2


def test_the_second_of_two_clicks_does_not_say_that_the_items_changed(client, procurement):
    first = _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    pen = {"short_description": "Caneta", "description": "Caneta azul", "unit": "CAT:CX"}
    _add(procurement, "20", EDUCATION, **pen)
    _add(procurement, "12", HEALTH, **pen)
    keys = [key for key in _keys(client, procurement) if key.startswith(f"{first.id}-")]

    for _ in range(2):
        assert _post(client, procurement, keys).status_code == 302

    assert procurement.requested_items.count() == 3


def test_a_forged_group_is_only_ignored(client, procurement):
    _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)

    assert _post(client, procurement, ["9" * 5000]).status_code == 302
    assert procurement.requested_items.count() == 2


def test_a_sum_that_does_not_fit_the_field_is_not_offered(procurement):
    _add(procurement, "60000000000000000000", EDUCATION)
    _add(procurement, "60000000000000000000", HEALTH)

    assert find_joinable_groups(procurement) == []


def test_an_import_confirmed_again_after_joining_does_not_come_in_twice(client, procurement):
    """The old page still has the button; the row count is the same as before the import."""
    first = _add(procurement, "10", EDUCATION)
    header = ("Nome", "Descrição", "Quantidade", "Unidade", "Secretaria")
    row = (first.short_description, first.description, 5, "Resma", HEALTH)
    read = client.post(
        reverse("procurement:item_import", args=[procurement.id]),
        {"spreadsheet": SimpleUploadedFile("itens.xlsx", xlsx([header, row]))},
    )
    payload = re.search(r'name="payload" value="([^"]+)"', read.content.decode()).group(1)
    confirm = reverse("procurement:item_import_confirm", args=[procurement.id])
    assert client.post(confirm, {"payload": payload}).status_code == 302
    _join(client, procurement, first)

    response = client.post(confirm, {"payload": payload})

    assert "mudaram enquanto" in response.content.decode()
    first.refresh_from_db()
    assert first.quantity == Decimal("15")
    assert procurement.requested_items.count() == 1


# What the person sees


def test_the_process_page_offers_the_sum_only_when_there_is_one_to_make(client, procurement):
    url = reverse("procurement:item_consolidation", args=[procurement.id])
    detail = reverse("procurement:detail", args=[procurement.id])
    first = _add(procurement, "120", EDUCATION)
    assert url not in client.get(detail).content.decode()

    _add(procurement, "50", HEALTH)
    page = client.get(detail).content.decode()
    assert "1 item foi pedido por mais de uma secretaria" in page
    assert url in page

    _join(client, procurement, first)
    page = client.get(detail).content.decode()
    assert url not in page
    assert "Secretaria de Educação: 120" in page
    assert "Secretaria de Saúde: 50" in page


def test_the_page_shows_each_quantity_and_the_sum_before_anything_changes(client, procurement):
    _add(procurement, "1200", EDUCATION)
    _add(procurement, "50", "")

    page = client.get(
        reverse("procurement:item_consolidation", args=[procurement.id])
    ).content.decode()

    assert page.count('name="group"') == page.count("checked") == 1
    assert "Secretaria de Educação: 1.200" in page
    assert "Sem secretaria informada: 50" in page
    assert "1.250" in page
    assert procurement.requested_items.count() == 2


def test_the_page_goes_back_to_the_process_when_there_is_nothing_to_join(client, procurement):
    _add(procurement, "120", EDUCATION)

    response = client.get(reverse("procurement:item_consolidation", args=[procurement.id]))

    assert response.status_code == 302


def test_the_departments_of_a_page_come_in_one_query(
    client, procurement, django_assert_num_queries
):
    for number in range(6):
        item = _add(procurement, "10", "", description=f"Item {number}")
        item.department_quantities.create(department=EDUCATION, quantity=Decimal("10"))

    loaded = repository.get_procurement(procurement.id)
    with django_assert_num_queries(0):
        assert all(len(item.department_shares) == 1 for item in loaded.items)


# Editing a joined item


def _edit_data(item, **quantities):
    return {
        "short_description": item.short_description,
        "description": item.description,
        "unit": item.unit,
        **quantities,
    }


@pytest.fixture
def joined(client, procurement):
    item = _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    _join(client, procurement, item)
    return item


def test_editing_a_joined_item_asks_the_quantity_of_each_department(client, joined):
    first, second = joined.department_quantities.all()
    url = reverse("procurement:item_edit", args=[joined.id])

    page = client.get(url).content.decode()
    assert "Quantidade, Secretaria de Educação" in page
    assert 'name="quantity"' not in page
    assert 'name="requesting_department"' not in page

    response = client.post(
        url, _edit_data(joined, **{f"share_{first.id}": "1.000", f"share_{second.id}": "50"})
    )

    assert response.status_code == 302
    joined.refresh_from_db()
    assert joined.quantity == Decimal("1050")
    assert _shares(joined) == [(EDUCATION, Decimal("1000")), (HEALTH, Decimal("50"))]


def test_a_wrong_quantity_of_one_department_changes_nothing(client, joined):
    first, second = joined.department_quantities.all()

    response = client.post(
        reverse("procurement:item_edit", args=[joined.id]),
        _edit_data(joined, **{f"share_{first.id}": "abc", f"share_{second.id}": "60"}),
    )

    assert response.status_code == 200
    joined.refresh_from_db()
    assert joined.quantity == Decimal("170")
    assert _shares(joined) == [(EDUCATION, Decimal("120")), (HEALTH, Decimal("50"))]


def test_quantities_whose_sum_does_not_fit_are_refused_on_the_form(client, joined):
    first, second = joined.department_quantities.all()
    huge = "9" * 20

    response = client.post(
        reverse("procurement:item_edit", args=[joined.id]),
        _edit_data(joined, **{f"share_{first.id}": huge, f"share_{second.id}": huge}),
    )

    assert response.status_code == 200
    assert "A soma das quantidades excede o limite" in response.content.decode()
    joined.refresh_from_db()
    assert joined.quantity == Decimal("170")


# Two clicks at the same time


@pytest.mark.django_db(transaction=True)
def test_two_clicks_at_the_same_time_sum_only_once(client, procurement, django_user_model):
    user = django_user_model.objects.create(username="servidora-ficticia")
    first = _add(procurement, "120", EDUCATION)
    _add(procurement, "50", HEALTH)
    keys = _keys(client, procurement)
    barrier = threading.Barrier(2)
    statuses = []

    def click():
        browser = Client()
        browser.force_login(user)
        barrier.wait(timeout=10)
        try:
            statuses.append(_post(browser, procurement, keys).status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=click) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert statuses == [302, 302]
    first.refresh_from_db()
    assert first.quantity == Decimal("170")
    assert _shares(first) == [(EDUCATION, Decimal("120")), (HEALTH, Decimal("50"))]


# Where the quantity of each department goes


@pytest.fixture
def surveyed():
    """A closed survey whose item came from two departments, ready to be issued."""
    procurement = closed_procurement()
    item = procurement.requested_items.get()
    item.department_quantities.create(department=EDUCATION, quantity=Decimal("6"))
    item.department_quantities.create(department="", quantity=Decimal("4"))
    return procurement


def _issue(procurement, django_user_model, render_pdf=lambda document: b"%PDF-1.7"):
    return issuance.issue_quotation_map(
        procurement.id,
        user=django_user_model.objects.create(username="emissor"),
        research_responsible="Responsável Fictício",
        render_pdf=render_pdf,
    )


def test_the_screening_page_says_what_each_department_asked_for(client, surveyed, monkeypatch):
    monkeypatch.setattr(views, "search_function", lambda *args, **kwargs: [])
    item = surveyed.requested_items.get()

    page = client.get(reverse("pricing:screening", args=[item.id])).content.decode()

    assert "Secretaria de Educação: 6; Sem secretaria informada: 4" in page


def test_the_issued_map_freezes_the_quantity_of_each_department(surveyed, django_user_model):
    record = _issue(surveyed, django_user_model)

    (item,) = json.loads(record.canonical_text)["itens"]
    assert item["quantidades_por_secretaria"] == [
        {"secretaria": EDUCATION, "quantidade": "6"},
        {"secretaria": "", "quantidade": "4"},
    ]


def test_the_document_shows_the_quantity_of_each_department(
    surveyed, django_user_model, monkeypatch
):
    pages = []
    real = quotation_map_pdf.render_to_string
    monkeypatch.setattr(
        quotation_map_pdf,
        "render_to_string",
        lambda *args, **kwargs: pages.append(real(*args, **kwargs)) or pages[-1],
    )

    _issue(surveyed, django_user_model, quotation_map_pdf.render_quotation_map_pdf)

    assert "Secretaria de Educação: 6; Sem secretaria informada: 4" in pages[-1]


def test_an_item_of_one_department_has_no_list_of_them(django_user_model):
    record = _issue(closed_procurement(), django_user_model)

    assert "quantidades_por_secretaria" not in record.canonical_text


def test_a_map_of_the_previous_form_is_not_taken_for_a_changed_survey(
    client, django_user_model, monkeypatch
):
    """The form got a new key, but the survey behind an older version is still the same."""
    procurement = closed_procurement()
    with monkeypatch.context() as before:
        before.setattr(canonical_form, "CANONICAL_FORM_VERSION", 2)
        before.setattr(issuance, "CANONICAL_FORM_VERSION", 2)
        _issue(procurement, django_user_model)
    url = reverse("procurement:detail", args=[procurement.id])

    assert "A pesquisa mudou" not in client.get(url).content.decode()

    item = procurement.requested_items.get()
    item.department_quantities.create(department=EDUCATION, quantity=item.quantity)
    assert "A pesquisa mudou depois da versão 1" in client.get(url).content.decode()
