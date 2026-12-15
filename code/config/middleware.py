from urllib.parse import urlsplit, urlunsplit

from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse
from django.shortcuts import resolve_url
from django.utils.cache import add_never_cache_headers
from django.utils.http import url_has_allowed_host_and_scheme


class HtmxLoginRequiredMiddleware(LoginRequiredMiddleware):
    """Return 401 with HX-Redirect for expired-session HTMX requests."""

    def handle_no_permission(self, request, view_func):
        if request.headers.get("HX-Request", "").lower() != "true":
            return super().handle_no_permission(request, view_func)

        next_path = request.get_full_path()
        current_url = request.headers.get("HX-Current-URL", "").strip()
        if current_url and url_has_allowed_host_and_scheme(
            current_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            parsed = urlsplit(current_url)
            next_path = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))

        resolved_login_url = resolve_url(self.get_login_url(view_func))
        redirect_response = redirect_to_login(
            next_path,
            resolved_login_url,
            self.get_redirect_field_name(view_func),
        )
        return HttpResponse(
            status=401,
            headers={"HX-Redirect": redirect_response["Location"]},
        )


class NeverCacheMiddleware:
    """Disable browser and proxy caching for all dynamic responses."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        add_never_cache_headers(response)
        return response
