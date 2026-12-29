"""The page that shows which rows are equal and joins the ones the person marks."""

from django.http import Http404
from django.shortcuts import redirect, render

from . import repository
from .consolidation import find_joinable_groups, join_groups
from .links import procurement_detail_url
from .views import demo_read_only_response

_NOTHING_MARKED = "Marque pelo menos um item para juntar."
_ITEMS_CHANGED = "Os itens mudaram enquanto você conferia. Veja a soma de novo antes de juntar."


def item_consolidation(request, procurement_id: int):
    procurement = repository.get_procurement(procurement_id)
    if procurement is None:
        raise Http404
    if procurement.is_demo:
        return demo_read_only_response()

    marked = set(request.POST.getlist("group"))
    notice = _NOTHING_MARKED if request.method == "POST" else ""
    if marked:
        if join_groups(procurement, marked):
            return redirect(procurement_detail_url(procurement.id, "items"))
        procurement = repository.get_procurement(procurement_id)
        notice = _ITEMS_CHANGED
    groups = find_joinable_groups(procurement)
    if not groups:
        return redirect(procurement_detail_url(procurement.id, "items"))
    return render(
        request,
        "procurement/item_consolidation.html",
        {
            "procurement": procurement,
            "groups": groups,
            "joinable_count": sum(not group.blocked for group in groups),
            "notice": notice,
        },
    )
