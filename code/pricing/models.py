from django.db import models, transaction
from django.utils import timezone

from procurement.models import Procurement, RequestedItem

from .estimation import EstimationMethod

ESTIMATION_METHOD_CHOICES = [
    (EstimationMethod.MEAN.value, "Média"),
    (EstimationMethod.MEDIAN.value, "Mediana"),
    (EstimationMethod.MIN.value, "Menor valor"),
]
_VALID_ESTIMATION_METHOD_VALUES = ["", *(m.value for m in EstimationMethod)]


class PriceSurvey(models.Model):
    procurement = models.OneToOneField(
        Procurement,
        on_delete=models.CASCADE,
        related_name="price_survey",
    )
    estimation_method = models.CharField(
        max_length=16,
        choices=ESTIMATION_METHOD_CHOICES,
        blank=True,
        default="",
    )
    methodology_justification = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(estimation_method__in=_VALID_ESTIMATION_METHOD_VALUES),
                name="valid_price_survey_estimation_method",
            ),
        ]

    def __str__(self) -> str:
        return f"PriceSurvey procurement={self.procurement_id}: {self.estimation_method or '-'}"

    @classmethod
    def record(
        cls,
        procurement: Procurement,
        *,
        estimation_method: str,
        methodology_justification: str,
    ) -> PriceSurvey:
        now = timezone.now()
        rows = cls.objects.bulk_create(
            [
                cls(
                    procurement=procurement,
                    estimation_method=estimation_method,
                    methodology_justification=methodology_justification,
                    created_at=now,
                    updated_at=now,
                )
            ],
            update_conflicts=True,
            unique_fields=["procurement"],
            update_fields=[
                "estimation_method",
                "methodology_justification",
                "updated_at",
            ],
        )
        return rows[0]

    @classmethod
    def record_started(cls, procurement: Procurement | int) -> PriceSurvey:
        """Record the survey start timestamp on first screening; immutable once set."""
        procurement_id = procurement.pk if isinstance(procurement, Procurement) else procurement
        now = timezone.now()
        with transaction.atomic():
            cls.objects.bulk_create(
                [
                    cls(
                        procurement_id=procurement_id,
                        started_at=now,
                        created_at=now,
                        updated_at=now,
                    )
                ],
                ignore_conflicts=True,
            )
            cls.objects.filter(
                procurement_id=procurement_id,
                started_at__isnull=True,
            ).update(started_at=now, updated_at=now)
        return cls.objects.get(procurement_id=procurement_id)

    @classmethod
    def close(cls, procurement: Procurement | int) -> PriceSurvey:
        """Record the survey closing timestamp once started; idempotent if already closed."""
        procurement_id = procurement.pk if isinstance(procurement, Procurement) else procurement
        now = timezone.now()
        with transaction.atomic():
            cls.objects.filter(
                procurement_id=procurement_id,
                started_at__isnull=False,
                closed_at__isnull=True,
            ).update(closed_at=now, updated_at=now)
        return cls.objects.get(procurement_id=procurement_id)


class ItemEstimation(models.Model):
    item = models.OneToOneField(
        RequestedItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="item_estimation",
    )
    recorded_item_id = models.PositiveBigIntegerField()
    item_short_description = models.CharField(max_length=255, blank=True, default="")
    item_description = models.TextField(blank=True, default="")
    estimation_method = models.CharField(
        max_length=16,
        choices=ESTIMATION_METHOD_CHOICES,
        blank=True,
        default="",
    )
    method_justification = models.TextField(blank=True, default="")
    sample_justification = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(estimation_method__in=_VALID_ESTIMATION_METHOD_VALUES),
                name="valid_item_estimation_method",
            ),
        ]

    def __str__(self) -> str:
        ref = self.item_id if self.item_id is not None else self.recorded_item_id
        return f"ItemEstimation item={ref}: {self.estimation_method or '-'}"

    @classmethod
    def record_method(
        cls,
        item: RequestedItem,
        *,
        estimation_method: str,
        method_justification: str,
    ) -> ItemEstimation:
        now = timezone.now()
        rows = cls.objects.bulk_create(
            [
                cls(
                    item=item,
                    recorded_item_id=item.id,
                    item_short_description=item.short_description,
                    item_description=item.description,
                    estimation_method=estimation_method,
                    method_justification=method_justification,
                    created_at=now,
                    updated_at=now,
                )
            ],
            update_conflicts=True,
            unique_fields=["item"],
            update_fields=[
                "estimation_method",
                "method_justification",
                "recorded_item_id",
                "item_short_description",
                "item_description",
                "updated_at",
            ],
        )
        return rows[0]

    @classmethod
    def record_sample_justification(
        cls,
        item: RequestedItem,
        *,
        sample_justification: str,
    ) -> ItemEstimation:
        now = timezone.now()
        rows = cls.objects.bulk_create(
            [
                cls(
                    item=item,
                    recorded_item_id=item.id,
                    item_short_description=item.short_description,
                    item_description=item.description,
                    sample_justification=sample_justification,
                    created_at=now,
                    updated_at=now,
                )
            ],
            update_conflicts=True,
            unique_fields=["item"],
            update_fields=[
                "sample_justification",
                "recorded_item_id",
                "item_short_description",
                "item_description",
                "updated_at",
            ],
        )
        return rows[0]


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
    manually_disregarded = models.BooleanField(default=False)
    disregard_justification = models.TextField(blank=True, default="")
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
            models.CheckConstraint(
                condition=models.Q(manually_disregarded=False)
                | (
                    models.Q(decision=_ScreeningDecisionChoice.ACCEPT)
                    & ~models.Q(disregard_justification__regex=r"^\s*$")
                ),
                name="valid_manual_disregard",
            ),
        ]

    def __str__(self) -> str:
        ref = self.item_id if self.item_id is not None else self.recorded_item_id
        return f"ScreeningDecision item={ref} candidate={self.candidate_id}: {self.decision}"

    @classmethod
    def record(
        cls,
        item: RequestedItem,
        candidate_id: int,
        decision: str,
    ) -> ScreeningDecision:
        now = timezone.now()
        update_fields = [
            "decision",
            "recorded_item_id",
            "item_short_description",
            "item_description",
            "updated_at",
        ]
        if decision != cls.Decision.ACCEPT:
            update_fields.extend(["manually_disregarded", "disregard_justification"])
        rows = cls.objects.bulk_create(
            [
                cls(
                    item=item,
                    recorded_item_id=item.id,
                    item_short_description=item.short_description,
                    item_description=item.description,
                    candidate_id=candidate_id,
                    decision=decision,
                    manually_disregarded=False,
                    disregard_justification="",
                    created_at=now,
                    updated_at=now,
                )
            ],
            update_conflicts=True,
            unique_fields=["item", "candidate_id"],
            update_fields=update_fields,
        )
        if decision == cls.Decision.ACCEPT:
            rows[0].refresh_from_db()
        return rows[0]

    @classmethod
    def disregard(
        cls,
        item: RequestedItem,
        candidate_id: int,
        justification: str,
    ) -> ScreeningDecision:
        cleaned = (justification or "").strip()
        if not cleaned:
            raise ValueError("Disregard justification is required.")
        now = timezone.now()
        updated = cls.objects.filter(
            item=item,
            candidate_id=candidate_id,
            decision=cls.Decision.ACCEPT,
        ).update(
            manually_disregarded=True,
            disregard_justification=cleaned,
            updated_at=now,
        )
        if not updated:
            raise ValueError("Only accepted candidates can be manually disregarded.")
        return cls.objects.get(item=item, candidate_id=candidate_id)

    @classmethod
    def restore_disregarded(
        cls,
        item: RequestedItem,
        candidate_id: int,
    ) -> ScreeningDecision:
        now = timezone.now()
        updated = cls.objects.filter(
            item=item,
            candidate_id=candidate_id,
            decision=cls.Decision.ACCEPT,
        ).update(
            manually_disregarded=False,
            disregard_justification="",
            updated_at=now,
        )
        if not updated:
            raise ValueError("Only accepted candidates can be restored.")
        return cls.objects.get(item=item, candidate_id=candidate_id)
