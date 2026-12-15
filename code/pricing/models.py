from django.db import models

from procurement.models import RequestedItem


class ScreeningQuery(models.Model):
    item = models.ForeignKey(
        RequestedItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="screening_queries",
    )
    recorded_item_id = models.PositiveBigIntegerField()
    item_short_description = models.CharField(max_length=255, blank=True, default="")
    item_description = models.TextField(blank=True, default="")
    query_text = models.TextField()
    is_item_text = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        ref = self.item_id if self.item_id is not None else self.recorded_item_id
        return f"ScreeningQuery item={ref}: {self.query_text[:50]}"


class _ScreeningDecisionChoice(models.TextChoices):
    ACCEPT = "accept", "Aceitar"
    REJECT = "reject", "Descartar"


class ScreeningDecision(models.Model):
    Decision = _ScreeningDecisionChoice

    item = models.ForeignKey(
        RequestedItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="screening_decisions",
    )
    recorded_item_id = models.PositiveBigIntegerField()
    item_short_description = models.CharField(max_length=255, blank=True, default="")
    item_description = models.TextField(blank=True, default="")
    candidate_id = models.PositiveBigIntegerField()
    decision = models.CharField(max_length=16, choices=Decision.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["item", "candidate_id"],
                name="unique_screening_decision_item_candidate",
            ),
            models.CheckConstraint(
                condition=models.Q(decision__in=_ScreeningDecisionChoice.values),
                name="valid_screening_decision_value",
            ),
        ]

    def __str__(self) -> str:
        ref = self.item_id if self.item_id is not None else self.recorded_item_id
        return f"ScreeningDecision item={ref} candidate={self.candidate_id}: {self.decision}"
