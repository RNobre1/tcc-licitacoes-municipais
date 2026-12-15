from django.db import models

from procurement.models import RequestedItem


class ScreeningQuery(models.Model):
    item = models.ForeignKey(
        RequestedItem,
        on_delete=models.CASCADE,
        related_name="screening_queries",
    )
    query_text = models.TextField()
    is_item_text = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"ScreeningQuery item={self.item_id}: {self.query_text[:50]}"
