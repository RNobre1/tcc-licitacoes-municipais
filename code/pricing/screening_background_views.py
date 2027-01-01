"""The address the strip of the screen asks in rounds: GET opens a session, POST runs its actions.

The screen does not change while this runs: the answers are kept, and the list shows them only when
the person opens the page again, as with any other load of the screen.
"""

import re

from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.views.decorators.http import require_http_methods

from procurement.repository import get_item

from . import screening_background
from .screening_filters import read_filters
from .views import parse_screening_page, resolve_screening_query

MAX_SHOWN_PRICES = 100
SHOWN_PARAM = "shown"
SESSION_KEY_PATTERN = re.compile(r"[0-9a-f]{32}")


def _shown_prices(raw: str | None) -> list[int]:
    """The ids of the prices the screen shows, as the strip reads them from the list."""
    if not raw:
        return []
    return [int(part) for part in raw.split(",")[:MAX_SHOWN_PRICES] if part.isdigit()]


@require_http_methods(["GET", "POST"])
def pncp_background(request, item_id: int):
    item = get_item(item_id)
    if item is None:
        raise Http404("Item not found")

    if request.method == "GET":
        query, _, _ = resolve_screening_query(item, request.GET.get("query"))
        filters, _, _ = read_filters(request.GET)
        current_page = parse_screening_page(request.GET.get("page"))
        session = screening_background.open_session(
            item,
            query,
            filters,
            _shown_prices(request.GET.get(SHOWN_PARAM)),
            page=current_page,
        )
        key = screening_background.new_session_key()
        screening_background.save_session(
            screening_background.session_key(request.user.pk, item.pk, key), session
        )
        return JsonResponse({"key": key, **session.snapshot()})

    key = request.POST.get("key", "")
    if not SESSION_KEY_PATTERN.fullmatch(key):
        return HttpResponseBadRequest("Unknown session")
    cache_key = screening_background.session_key(request.user.pk, item.pk, key)
    session = screening_background.load_session(cache_key)
    if session is None:
        return JsonResponse({"expired": True}, status=409)
    action = request.POST.get("action")
    if action == "step":
        screening_background.consult_round(session)
    elif action == "retry":
        screening_background.retry_failed(session)
    else:
        return HttpResponseBadRequest("Unknown action")
    screening_background.save_session(cache_key, session)
    return JsonResponse(session.snapshot())
