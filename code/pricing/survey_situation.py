"""Situation of each price survey, in the few words the process list has room for."""

from collections.abc import Iterable

from pricing.models import IssuedQuotationMap, PriceSurvey

NOT_STARTED = "Não iniciada"
IN_PROGRESS = "Em andamento"
CLOSED = "Encerrada"
MAP_ISSUED = "Mapa emitido"


def survey_situations(procurement_ids: Iterable[int]) -> dict[int, str]:
    """Map every procurement to its situation, in two queries whatever the number of rows."""
    ids = list(procurement_ids)
    situations = dict.fromkeys(ids, NOT_STARTED)
    surveys = PriceSurvey.objects.filter(procurement_id__in=ids, started_at__isnull=False)
    for procurement_id, closed_at in surveys.values_list("procurement_id", "closed_at"):
        situations[procurement_id] = IN_PROGRESS if closed_at is None else CLOSED
    issued = IssuedQuotationMap.objects.filter(procurement_id__in=ids).order_by()
    for procurement_id in issued.values_list("procurement_id", flat=True).distinct():
        situations[procurement_id] = MAP_ISSUED
    return situations
