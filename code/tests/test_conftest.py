from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from tests.conftest import LOGIN_MIDDLEWARES


def test_unmarked_test_strips_login_middleware_from_settings(settings):
    for middleware in LOGIN_MIDDLEWARES:
        assert middleware not in settings.MIDDLEWARE


def test_anonymous_client_is_unauthenticated_without_db(anonymous_client):
    assert isinstance(anonymous_client, Client)
    assert "sessionid" not in anonymous_client.cookies
    response = anonymous_client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"] == reverse("procurement:list")


def test_logged_in_client_authenticates_synthetic_field_user(logged_in_client):
    user_id = logged_in_client.session.get("_auth_user_id")
    assert user_id is not None
    user = get_user_model().objects.get(pk=user_id)
    assert user.username == "field-user"
