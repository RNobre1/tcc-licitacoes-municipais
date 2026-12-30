from django.db import transaction
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import redirect, render

from pricing.models import (
    ESTIMATION_METHOD_CHOICES,
    PriceSurvey,
    lock_price_survey_for_item_writes,
)
from pricing.price_age import summarize_old_contract_warnings
from pricing.quotation_map_section import build_quotation_map_section
from pricing.survey_situation import survey_situations
from pricing.views import can_close_price_survey, summarize_procurement_estimation

from . import repository
from .consolidation import find_joinable_groups
from .forms import ProcurementForm, RequestedItemForm
from .links import procurement_detail_url

_DEMO_READ_ONLY_MESSAGE = (
    "Processos de demonstração são somente leitura: "
    "não é possível adicionar, editar ou remover itens."
)


def demo_read_only_response():
    return HttpResponseForbidden(_DEMO_READ_ONLY_MESSAGE, content_type="text/plain; charset=utf-8")


def home(request):
    return redirect("procurement:list")


def procurement_list(request):
    procurements = repository.list_procurements()
    return render(
        request,
        "procurement/procurement_list.html",
        {
            "procurements": procurements,
            "situations": survey_situations(procurement.id for procurement in procurements),
        },
    )


def procurement_create(request):
    if request.method == "POST":
        form = ProcurementForm(request.POST)
        if form.is_valid():
            procurement = form.save()
            return redirect("procurement:detail", procurement_id=procurement.id)
    else:
        form = ProcurementForm()
    return render(request, "procurement/procurement_form.html", {"form": form})


def procurement_detail(request, procurement_id: int):
    procurement = repository.get_procurement(procurement_id)
    if procurement is None:
        raise Http404

    if procurement.is_demo:
        if request.method == "POST":
            return demo_read_only_response()
        item_form = None
    elif request.method == "POST":
        item_form = RequestedItemForm(request.POST)
        if item_form.is_valid():
            with transaction.atomic():
                lock_price_survey_for_item_writes(procurement.pk)
                item = item_form.save(commit=False)
                item.procurement = procurement
                item.save()
            return redirect(procurement_detail_url(procurement.id, f"item-{item.id}"))
        item_form.focus_first_error()
    else:
        item_form = RequestedItemForm()
    return render_procurement_detail(request, procurement, item_form=item_form)


def render_procurement_detail(
    request, procurement, *, item_form: RequestedItemForm | None = None, import_error: str = ""
):
    """The page of one process; a refused spreadsheet comes back here with its reason."""
    if item_form is None and not procurement.is_demo:
        item_form = RequestedItemForm()
    price_survey = PriceSurvey.objects.filter(procurement=procurement).first()
    estimation_summary = summarize_procurement_estimation(procurement, price_survey=price_survey)
    old_contract_warnings = summarize_old_contract_warnings(
        estimation_summary, price_survey=price_survey
    )
    can_close_survey = (
        price_survey is not None
        and price_survey.closed_at is None
        and can_close_price_survey(price_survey, estimation_summary)
    )
    item_summaries = estimation_summary.item_summaries
    research_started = price_survey is not None and price_survey.started_at is not None
    return render(
        request,
        "procurement/procurement_detail.html",
        {
            "procurement": procurement,
            "item_form": item_form,
            # Registering items comes first; once the research starts the form gets out of the way.
            "item_form_open": not import_error
            and (not research_started or getattr(item_form, "is_bound", False)),
            "import_error": import_error,
            "joinable_group_count": (
                0 if procurement.is_demo else len(find_joinable_groups(procurement))
            ),
            "priced_item_count": sum(
                summary.price_count > 0 for summary in item_summaries.values()
            ),
            "price_survey": price_survey,
            "estimation_method_choices": ESTIMATION_METHOD_CHOICES,
            "survey_pending_labels": estimation_summary.survey_pending_labels,
            "old_contract_warnings": old_contract_warnings,
            "item_summaries": item_summaries,
            "can_close_survey": can_close_survey,
            "quotation_map": build_quotation_map_section(
                procurement,
                price_survey=price_survey,
                summary=estimation_summary,
                user=request.user,
            ),
        },
    )


def item_edit(request, item_id: int):
    item = repository.get_item(item_id)
    if item is None:
        raise Http404

    if item.procurement.is_demo:
        return demo_read_only_response()

    if request.method == "POST":
        form = RequestedItemForm(request.POST, instance=item)
        if form.is_valid():
            with transaction.atomic():
                lock_price_survey_for_item_writes(item.procurement_id)
                form.save()
            return redirect(procurement_detail_url(item.procurement_id, f"item-{item.id}"))
        form.focus_first_error()
    else:
        form = RequestedItemForm(instance=item)

    return render(
        request,
        "procurement/item_form.html",
        {"form": form, "item": item, "procurement": item.procurement},
    )


def item_delete(request, item_id: int):
    item = repository.get_item(item_id)
    if item is None:
        raise Http404

    procurement = item.procurement
    if procurement.is_demo:
        return demo_read_only_response()

    if request.method == "POST":
        with transaction.atomic():
            lock_price_survey_for_item_writes(procurement.pk)
            item.delete()
        return redirect(procurement_detail_url(procurement.id, "items"))

    return render(
        request,
        "procurement/item_confirm_delete.html",
        {"item": item, "procurement": procurement},
    )
