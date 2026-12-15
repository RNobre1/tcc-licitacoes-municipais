import ipaddress
import logging
import threading
import time

from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.utils.crypto import salted_hmac

logger = logging.getLogger(__name__)

THROTTLE_MESSAGE = "Muitas tentativas de entrada. Aguarde alguns minutos e tente de novo."
THROTTLE_FREE_FAILURES = 5
THROTTLE_MAX_WAIT_SECONDS = 900
THROTTLE_TTL_SECONDS = 24 * 60 * 60

throttle_clock = time.monotonic
_THROTTLE_LOCK = threading.Lock()


def _normalize_client_ip(client_ip: str) -> str:
    raw = client_ip.strip()
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


def _throttle_key(client_ip: str) -> tuple[str, str]:
    normalized = _normalize_client_ip(client_ip)
    digest = salted_hmac("config.login_throttle", normalized, algorithm="sha256").hexdigest()
    return digest, f"login_throttle:{digest}"


def _wait_seconds(failures: int) -> int:
    if failures < THROTTLE_FREE_FAILURES:
        return 0
    return min(2 ** (failures - THROTTLE_FREE_FAILURES), THROTTLE_MAX_WAIT_SECONDS)


class ThrottledLoginView(LoginView):
    """Login view enforcing per-IP exponential backoff without locking accounts."""

    template_name = "registration/login.html"

    def _client_ip(self, request) -> str:
        return request.META.get("REMOTE_ADDR", "")

    def _check_throttled(self, client_ip: str) -> int | None:
        _, cache_key = _throttle_key(client_ip)
        with _THROTTLE_LOCK:
            entry = cache.get(cache_key)
            if entry is None:
                return None
            failures = entry["failures"]
            last_failure = entry["last_failure"]
            now = throttle_clock()
            if (now - last_failure) >= THROTTLE_TTL_SECONDS:
                cache.delete(cache_key)
                return None
            wait = _wait_seconds(failures)
            if wait > 0 and (now - last_failure) < wait:
                return failures
            return None

    def post(self, request, *args, **kwargs):
        client_ip = self._client_ip(request)
        digest, _ = _throttle_key(client_ip)
        throttled_failures = self._check_throttled(client_ip)
        if throttled_failures is not None:
            logger.warning(
                "Throttled login attempt (failures=%s) for key=%s",
                throttled_failures,
                digest,
            )
            form = self.form_class(request=request)
            form.cleaned_data = {}
            form.add_error(None, THROTTLE_MESSAGE)
            return self.render_to_response(self.get_context_data(form=form), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        _, cache_key = _throttle_key(self._client_ip(self.request))
        with _THROTTLE_LOCK:
            cache.delete(cache_key)
        return super().form_valid(form)

    def form_invalid(self, form):
        client_ip = self._client_ip(self.request)
        digest, cache_key = _throttle_key(client_ip)
        with _THROTTLE_LOCK:
            now = throttle_clock()
            entry = cache.get(cache_key)
            if entry is not None and (now - entry["last_failure"]) < THROTTLE_TTL_SECONDS:
                failures = entry["failures"] + 1
            else:
                failures = 1
            cache.set(
                cache_key,
                {"failures": failures, "last_failure": now},
                timeout=THROTTLE_TTL_SECONDS,
            )
        logger.warning("Failed login attempt (failures=%s) for key=%s", failures, digest)
        return super().form_invalid(form)
