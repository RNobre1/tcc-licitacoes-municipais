"""The page that shows which rows are equal and joins the ones the person marks."""

from django.http import Http404
from django.shortcuts import redirect, render

from . import repository
from .consolidation import find_joinable_groups, join_groups
from .links import procurement_detail_url
from .views import demo_read_only_response

_NOTHING_MARKED = "Marque pelo menos um item para juntar."


def item_consolidation(request, procurement_id: int):
    procurement = repository.get_procurement(procurement_id)
    if procurement is None:
        raise Http404
    if procurement.is_demo:
        return demo_read_only_response()

    marked = {int(key) for key in request.POST.getlist("group") if key.isdecimal()}
    if marked:
        join_groups(procurement, marked)
    groups = [] if marked else find_joinable_groups(procurement)
    if not groups:
        return redirect(procurement_detail_url(procurement.id, "items"))
    return render(
        request,
        "procurement/item_consolidation.html",
        {
            "procurement": procurement,
            "groups": groups,
            "joinable_count": sum(not group.blocked for group in groups),
            "notice": _NOTHING_MARKED if request.method == "POST" else "",
        },
    )
