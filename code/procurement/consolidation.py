"""Join the same item asked by several departments into one row, with the sum of all (RF03).

Only rows with the same name, specification and unit are joined: whether two different texts mean
the same item is a decision of the person, who can edit one of them until they are equal. Nothing
is joined without a confirmation, and the quantity of each department stays with the item.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from pricing.models import ScreeningDecision, lock_price_survey_for_item_writes

from . import repository
from .models import (
    QUANTITY_LIMIT,
    DepartmentQuantity,
    Procurement,
    RequestedItem,
    department_label,
)


@dataclass(frozen=True)
class JoinableGroup:
    """Equal rows of a process: which one stays, and what each department asked for."""

    items: tuple[RequestedItem, ...]
    numbers: tuple[int, ...]
    shares: tuple[tuple[str, Decimal], ...]
    priced: tuple[int, ...]

    @property
    def key(self) -> str:
        """The rows and the sum the person sees: with another row or sum, it is another key."""
        return f"{'-'.join(str(item.id) for item in self.items)}:{self.total.normalize():f}"

    @property
    def total(self) -> Decimal:
        return sum((quantity for _name, quantity in self.shares), Decimal(0))

    @property
    def labelled_shares(self) -> list[tuple[str, Decimal]]:
        return [(department_label(name), quantity) for name, quantity in self.shares]

    @property
    def blocked(self) -> bool:
        """With prices in two rows, one of the two choices would be lost."""
        return len(self.priced) > 1

    @property
    def survivor(self) -> RequestedItem:
        """The row that stays: the one with prices, so that the choice made is kept."""
        return self.items[self.numbers.index(self.priced[0])] if self.priced else self.items[0]


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(" .;,")


def _sum_by_department(items: list[RequestedItem]) -> tuple[tuple[str, Decimal], ...]:
    totals: dict[str, tuple[str, Decimal]] = {}
    for item in items:
        shares = [(share.department, share.quantity) for share in item.department_shares]
        for name, quantity in shares or [(item.requesting_department, item.quantity)]:
            first_name, total = totals.get(_plain(name), (name.strip(), Decimal(0)))
            totals[_plain(name)] = (first_name, total + quantity)
    return tuple(totals.values())


def find_joinable_groups(procurement: Procurement) -> list[JoinableGroup]:
    """Equal rows that come from at least two departments, in the order of the process.

    It reads `procurement.items`, which `repository.get_procurement` brings in one go.
    """
    equal: dict[tuple[str, str, str], list[tuple[int, RequestedItem]]] = {}
    for number, item in enumerate(procurement.items, start=1):
        key = (_plain(item.short_description), _plain(item.description), item.unit)
        equal.setdefault(key, []).append((number, item))
    repeated = [group for group in equal.values() if len(group) > 1]
    if not repeated:
        return []
    priced = set(
        ScreeningDecision.objects.filter(
            item__procurement=procurement, decision=ScreeningDecision.Decision.ACCEPT
        ).values_list("item_id", flat=True)
    )
    groups = [
        JoinableGroup(
            items=tuple(item for _number, item in group),
            numbers=tuple(number for number, _item in group),
            shares=_sum_by_department([item for _number, item in group]),
            priced=tuple(number for number, item in group if item.id in priced),
        )
        for group in repeated
    ]
    return [group for group in groups if len(group.shares) > 1 and group.total < QUANTITY_LIMIT]


def _row_ids(key: str) -> set[str]:
    return set(key.partition(":")[0].split("-"))


def join_groups(procurement: Procurement, chosen: Collection[str]) -> bool:
    """Join the chosen groups, each as the person saw it, and tell whether all of them were.

    A group that changed after the page was opened is left for the person to see again. One that
    is gone was joined by another click, and that is not a change.
    """
    seen_rows = set().union(*map(_row_ids, chosen))
    all_joined = True
    with transaction.atomic():
        # One write at a time: a double click waits here and then finds the rows already joined.
        Procurement.objects.select_for_update(no_key=True).get(pk=procurement.pk)
        lock_price_survey_for_item_writes(procurement.pk)
        # Read again under the lock: `procurement` came with its items, from before the wait.
        current = repository.get_procurement(procurement.pk)
        for group in find_joinable_groups(current):
            if group.key not in chosen or group.blocked:
                if seen_rows & _row_ids(group.key):
                    all_joined = False
                continue
            item = group.survivor
            RequestedItem.objects.filter(
                pk__in=[other.pk for other in group.items if other.pk != item.pk]
            ).delete()
            item.department_quantities.all().delete()
            DepartmentQuantity.objects.bulk_create(
                DepartmentQuantity(item=item, department=name, quantity=quantity)
                for name, quantity in group.shares
            )
            item.quantity = group.total
            item.requesting_department = ""
            item.save(update_fields=["quantity", "requesting_department"])
    return all_joined
