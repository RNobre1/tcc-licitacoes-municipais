from django.urls import reverse


def procurement_detail_url(procurement_id: int, fragment: str) -> str:
    """Return the procurement page URL for a section (#price-survey) or item row (#item-<pk>)."""
    return f"{reverse('procurement:detail', args=[procurement_id])}#{fragment}"
