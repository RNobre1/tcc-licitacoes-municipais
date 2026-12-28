from django.urls import reverse


def test_the_first_address_leads_straight_to_the_process_list(client):
    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == reverse("procurement:list")
