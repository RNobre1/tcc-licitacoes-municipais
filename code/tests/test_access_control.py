import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from django.urls import Resolver404, URLPattern, URLResolver, get_resolver, resolve, reverse
from django.utils.crypto import get_random_string

from pricing import views as pricing_views

pytestmark = [pytest.mark.enforce_login, pytest.mark.django_db]

PUBLIC_ROUTE_NAMES = {"login"}
REQUIRED_ROUTE_NAMES = {
    "procurement:home",
    "procurement:list",
    "procurement:detail",
    "pricing:screening",
    "pricing:decide",
    "pricing:survey",
    "pricing:close_survey",
    "pricing:item_method",
    "pricing:sample_justification",
    "pricing:disregard",
    "login",
    "logout",
}
LOGIN_MIDDLEWARE_CLASSES = {
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "config.middleware.HtmxLoginRequiredMiddleware",
}


def _collect_named_routes(patterns, prefix: str = "", namespace: str = "") -> list[tuple[str, str]]:
    """Walk URLResolver/URLPattern recursively and return (full_name, concrete_path) pairs."""
    collected: list[tuple[str, str]] = []
    for entry in patterns:
        raw_pattern = str(entry.pattern)
        combined = prefix + raw_pattern
        if isinstance(entry, URLResolver):
            ns = entry.namespace
            full_ns = f"{namespace}:{ns}" if namespace and ns else ns or namespace
            collected.extend(_collect_named_routes(entry.url_patterns, combined, full_ns))
        elif isinstance(entry, URLPattern):
            full_name = f"{namespace}:{entry.name}" if namespace and entry.name else entry.name
            concrete = "/" + re.sub(r"<[^>]+>", "1", combined).lstrip("/")
            collected.append((full_name or "", concrete))
    return collected


class _ErrorTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self._in_error = False
        self.chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        classes = (attr_map.get("class") or "").split()
        if "errorlist" in classes or "notice-error" in classes or attr_map.get("role") == "alert":
            self._in_error = True

    def handle_endtag(self, tag):
        if self._in_error and tag in {"ul", "div", "p"}:
            self._in_error = False

    def handle_data(self, data):
        if self._in_error:
            stripped = data.strip()
            if stripped:
                self.chunks.append(stripped)


def _extract_error_text(html: str) -> str:
    parser = _ErrorTextParser()
    parser.feed(html)
    return " ".join(parser.chunks)


def test_every_non_public_route_redirects_anonymous_get_and_post_to_login(
    anonymous_client, monkeypatch
):
    # Prevent views from loading embedding models or contacting Qdrant if reached before B1.
    monkeypatch.setattr(pricing_views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    routes = _collect_named_routes(get_resolver().url_patterns)
    found_names = {name for name, _ in routes if name}
    missing = REQUIRED_ROUTE_NAMES - found_names
    assert not missing, f"Sweep did not find expected routes: {sorted(missing)}"

    login_url = reverse("login")
    for name, path in routes:
        if name in PUBLIC_ROUTE_NAMES:
            continue
        for method in ("get", "post"):
            response = getattr(anonymous_client, method)(path)
            assert response.status_code == 302, (
                f"{method.upper()} {path} ({name}) returned {response.status_code}, expected 302"
            )
            location = response.headers.get("Location", "")
            assert location.startswith(login_url), (
                f"{method.upper()} {path} ({name}) redirected to {location!r}, expected {login_url}"
            )


def test_login_required_middleware_is_ordered_after_authentication_middleware():
    auth_idx = settings.MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware")
    login_indices = [
        idx for idx, mw in enumerate(settings.MIDDLEWARE) if mw in LOGIN_MIDDLEWARE_CLASSES
    ]
    assert login_indices, f"No login-enforcement middleware in {settings.MIDDLEWARE}"
    assert login_indices[0] > auth_idx


def test_login_page_renders_portuguese_form_without_authenticated_nav(anonymous_client):
    login_url = reverse("login")
    response = anonymous_client.get(login_url)
    assert response.status_code == 200
    html = response.content.decode("utf-8")

    assert '<html lang="pt-br">' in html
    assert f"<title>Entrar — {settings.SYSTEM_NAME}</title>" in html
    assert settings.SYSTEM_DESCRIPTION in html
    assert '<form method="post"' in html
    assert 'name="csrfmiddlewaretoken"' in html
    assert "Usuário" in html
    assert "Senha" in html
    assert ">Entrar</button>" in html
    assert reverse("procurement:list") not in html
    assert ">Processos<" not in html


def test_login_redirects_on_valid_credentials_and_avoids_account_enumeration(
    anonymous_client, django_user_model
):
    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)
    login_url = reverse("login")

    ok = anonymous_client.post(login_url, {"username": "field-user", "password": password})
    assert ok.status_code == 302
    assert ok.headers["Location"] == reverse("procurement:home")

    c_unknown = anonymous_client.__class__()
    resp_unknown = c_unknown.post(
        login_url, {"username": "nonexistent-user", "password": get_random_string(16)}
    )
    assert resp_unknown.status_code == 200

    c_wrong_pw = anonymous_client.__class__()
    resp_wrong_pw = c_wrong_pw.post(
        login_url, {"username": "field-user", "password": get_random_string(16)}
    )
    assert resp_wrong_pw.status_code == 200

    err_unknown = _extract_error_text(resp_unknown.content.decode("utf-8"))
    err_wrong_pw = _extract_error_text(resp_wrong_pw.content.decode("utf-8"))
    assert err_unknown
    assert err_unknown == err_wrong_pw


def test_login_ignores_external_next_redirect(anonymous_client, django_user_model):
    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)
    response = anonymous_client.post(
        reverse("login"),
        {"username": "field-user", "password": password, "next": "https://evil.example/"},
    )
    assert response.status_code == 302
    location = response.headers["Location"]
    assert "evil.example" not in location
    assert location == reverse("procurement:home")


def test_logout_is_post_only_and_clears_session(logged_in_client):
    logout_url = reverse("logout")
    assert logged_in_client.get(logout_url).status_code == 405

    post_resp = logged_in_client.post(logout_url)
    assert post_resp.status_code == 302
    assert post_resp.headers["Location"] == reverse("login")

    home_after = logged_in_client.get(reverse("procurement:home"))
    assert home_after.status_code == 302
    assert home_after.headers["Location"].startswith(reverse("login"))


def test_authenticated_header_has_post_logout_form_with_csrf(logged_in_client):
    response = logged_in_client.get(reverse("procurement:list"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")

    logout_url = reverse("logout")
    assert logout_url == "/accounts/logout/"
    form_match = re.search(
        rf'<form\s+method="post"\s+action="{re.escape(logout_url)}"[^>]*>(.*?)</form>',
        html,
        re.DOTALL,
    )
    assert form_match is not None
    form_body = form_match.group(1)
    assert 'name="csrfmiddlewaretoken"' in form_body
    assert "Sair" in form_body


def test_password_reset_and_change_routes_are_not_exposed(logged_in_client):
    assert logged_in_client.get("/accounts/password_reset/").status_code == 404
    assert logged_in_client.get("/accounts/password_change/").status_code == 404


def test_admin_stays_unrouted_per_decision_d5():
    """Permanent guard for Decision D5 (2026-12-15 hardening note): admin stays unrouted."""
    with pytest.raises(Resolver404):
        resolve("/admin/")


def _assert_hx_redirect(response, expected_login_path: str, expected_next: str) -> None:
    hx_redirect = response.headers["HX-Redirect"]
    parsed = urlsplit(hx_redirect)
    assert parsed.scheme == ""
    assert parsed.netloc == ""
    assert parsed.path == expected_login_path
    assert parse_qs(parsed.query) == {"next": [expected_next]}


def test_htmx_anonymous_post_returns_401_with_hx_redirect_from_current_url(anonymous_client):
    decide_url = reverse("pricing:decide", args=[1])
    login_url = reverse("login")

    resp_with_current = anonymous_client.post(
        decide_url,
        {"decision": "accept"},
        HTTP_HX_REQUEST="true",
        HTTP_HX_CURRENT_URL="http://testserver/items/1/screening/?expected_price=28.00",
    )
    assert resp_with_current.status_code == 401
    _assert_hx_redirect(
        resp_with_current,
        login_url,
        "/items/1/screening/?expected_price=28.00",
    )

    resp_without_current = anonymous_client.post(
        decide_url,
        {"decision": "accept"},
        HTTP_HX_REQUEST="true",
    )
    assert resp_without_current.status_code == 401
    _assert_hx_redirect(resp_without_current, login_url, decide_url)

    resp_unsafe_current = anonymous_client.post(
        decide_url,
        {"decision": "accept"},
        HTTP_HX_REQUEST="true",
        HTTP_HX_CURRENT_URL="https://evil.example/phish",
    )
    assert resp_unsafe_current.status_code == 401
    assert "evil.example" not in resp_unsafe_current.headers["HX-Redirect"]
    _assert_hx_redirect(resp_unsafe_current, login_url, decide_url)

    resp_plain = anonymous_client.post(decide_url, {"decision": "accept"})
    assert resp_plain.status_code == 302
    assert resp_plain.headers["Location"].startswith(login_url)
