from procurement.models import Procurement, RequestedItem


def list_procurements() -> list[Procurement]:
    return list(Procurement.objects.prefetch_related("requested_items").order_by("id"))


def get_procurement(procurement_id: int) -> Procurement | None:
    return (
        Procurement.objects.prefetch_related("requested_items__department_quantities")
        .filter(id=procurement_id)
        .first()
    )


def get_item(item_id: int) -> RequestedItem | None:
    return RequestedItem.objects.select_related("procurement").filter(id=item_id).first()


def get_procurement_for_item(item_id: int) -> Procurement | None:
    item = (
        RequestedItem.objects.select_related("procurement")
        .prefetch_related("procurement__requested_items")
        .filter(id=item_id)
        .first()
    )
    return item.procurement if item is not None else None
