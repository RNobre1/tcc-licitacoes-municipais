import datetime
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import models, transaction
from django.db.models import F, Value
from django.db.models.functions import Greatest
from django.utils import timezone

from ingestion.units import pricing_units_match
from procurement.models import Procurement, RequestedItem

from . import demo_data
from .candidates import Candidate, as_candidate, candidate_from_public_item
from .estimation import (
    SANITIZED_MEAN_LABEL,
    EstimationMethod,
    candidate_calculation_price,
    resolve_estimation_method,
)

ESTIMATION_METHOD_CHOICES = [
    (EstimationMethod.MEAN.value, "Média"),
    (EstimationMethod.MEDIAN.value, "Mediana"),
    (EstimationMethod.MIN.value, "Menor valor"),
    (EstimationMethod.SANITIZED_MEAN.value, SANITIZED_MEAN_LABEL),
]
_VALID_ESTIMATION_METHOD_VALUES = ["", *(m.value for m in EstimationMethod)]


def _resolve_candidate(
    candidate_id: int,
    *,
    item_id: int | None = None,
    lock_public_item: bool = False,
) -> Candidate | None:
    from ingestion.models import PublicItem

    qs = PublicItem.objects.select_for_update() if lock_public_item else PublicItem.objects
    public_item = qs.filter(pk=candidate_id).first()
    if public_item is not None:
        return candidate_from_public_item(public_item, item_id=item_id)

    demo_candidate = demo_data.get_candidate(candidate_id)
    if demo_candidate is not None and (item_id is None or demo_candidate.item_id == item_id):
        return as_candidate(demo_candidate)
    return None


def _effective_method_changed(
    before_survey_method: str,
    before_item_method: str,
    after_survey_method: str,
    after_item_method: str,
) -> bool:
    """Single rule: whether a survey or item method write changes an item's effective method."""
    before_effective, _ = resolve_estimation_method(before_survey_method, before_item_method)
    after_effective, _ = resolve_estimation_method(after_survey_method, after_item_method)
    return before_effective != after_effective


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
            models.CheckConstraint(
                condition=models.Q(closed_at__isnull=True)
                | (
                    models.Q(started_at__isnull=False)
                    & models.Q(closed_at__gte=models.F("started_at"))
                ),
                name="valid_price_survey_dates",
            ),
        ]

    def __str__(self) -> str:
        return f"PriceSurvey procurement={self.procurement_id}: {self.estimation_method or '-'}"

    @classmethod
    def advance_closing(
        cls,
        procurement_id: int,
        *,
        at: datetime.datetime | None = None,
    ) -> None:
        """Move closed_at forward monotonically when an already-closed survey changes."""
        target = timezone.now() if at is None else at
        target_value = Value(target, output_field=models.DateTimeField())
        cls.objects.filter(
            procurement_id=procurement_id,
            closed_at__isnull=False,
        ).update(
            closed_at=Greatest(F("closed_at"), target_value),
            updated_at=Greatest(F("updated_at"), target_value),
        )

    @classmethod
    def record(
        cls,
        procurement: Procurement,
        *,
        estimation_method: str,
        methodology_justification: str,
    ) -> PriceSurvey:
        now = timezone.now()
        with transaction.atomic():
            existing = (
                cls.objects.select_for_update()
                .filter(procurement=procurement)
                .values("estimation_method", "closed_at")
                .first()
            )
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
            if (
                existing is not None
                and existing["closed_at"] is not None
                and existing["estimation_method"] != estimation_method
            ):
                item_methods = list(
                    RequestedItem.objects.filter(procurement=procurement).values_list(
                        "item_estimation__estimation_method",
                        flat=True,
                    )
                )
                if any(
                    _effective_method_changed(
                        existing["estimation_method"],
                        item_method or "",
                        estimation_method,
                        item_method or "",
                    )
                    for item_method in item_methods
                ):
                    cls.advance_closing(procurement.pk, at=now)
            if existing is not None:
                rows[0].refresh_from_db()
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

    @classmethod
    def record_candidate_awarded_price(
        cls,
        public_item: Any,
        *,
        awarded_unit_price: Decimal,
        raw_record: Any | None = None,
    ) -> None:
        """Persist an on-demand awarded price and advance closed_at on affected surveys."""
        from ingestion.models import PublicItem, RawRecord

        class _LockOrderRetry(Exception):
            pass

        max_attempts = 3
        now = timezone.now()
        for attempt in range(max_attempts):
            try:
                with transaction.atomic():
                    affected_procurement_ids = ScreeningDecision.objects.filter(
                        candidate_id=public_item.pk,
                        decision=ScreeningDecision.Decision.ACCEPT,
                        item__isnull=False,
                    ).values_list("item__procurement_id", flat=True)
                    locked_surveys = list(
                        cls.objects.select_for_update()
                        .filter(procurement_id__in=affected_procurement_ids)
                        .order_by("pk")
                    )
                    locked_decision_rows = list(
                        ScreeningDecision.objects.select_for_update()
                        .filter(
                            candidate_id=public_item.pk,
                            decision=ScreeningDecision.Decision.ACCEPT,
                            item__isnull=False,
                        )
                        .order_by("pk")
                        .values_list("item_id", "manually_disregarded", "equivalent_to_unit")
                    )
                    locked_item = PublicItem.objects.select_for_update().get(pk=public_item.pk)

                    fresh_procurement_ids = set(
                        ScreeningDecision.objects.filter(
                            candidate_id=public_item.pk,
                            decision=ScreeningDecision.Decision.ACCEPT,
                            item__isnull=False,
                        ).values_list("item__procurement_id", flat=True)
                    )
                    locked_procurement_ids = {s.procurement_id for s in locked_surveys}
                    unseen_procurements = fresh_procurement_ids - locked_procurement_ids
                    if (
                        unseen_procurements
                        and cls.objects.filter(procurement_id__in=unseen_procurements).exists()
                    ):
                        if attempt < max_attempts - 1:
                            raise _LockOrderRetry
                        raise RuntimeError(
                            "Concurrent survey decision update prevented consistent closing update."
                        )

                    item_ids = [row[0] for row in locked_decision_rows]
                    item_info = (
                        {
                            item_id: (procurement_id, unit)
                            for item_id, procurement_id, unit in RequestedItem.objects.filter(
                                id__in=item_ids
                            ).values_list("id", "procurement_id", "unit")
                        }
                        if item_ids
                        else {}
                    )

                    if isinstance(raw_record, RawRecord):
                        if raw_record.pk is None:
                            raw_record.save()
                        locked_item.raw_records.add(raw_record)

                    before_candidate = candidate_from_public_item(locked_item)
                    if locked_item.awarded_unit_price != awarded_unit_price:
                        locked_item.awarded_unit_price = awarded_unit_price
                        locked_item.save(update_fields=["awarded_unit_price"])
                    after_candidate = candidate_from_public_item(locked_item)

                    decisions_by_procurement: dict[int, list[tuple[str, bool, str]]] = {}
                    for item_id, manually_disregarded, equivalent_to_unit in locked_decision_rows:
                        proc_id, unit = item_info[item_id]
                        decisions_by_procurement.setdefault(proc_id, []).append(
                            (unit, manually_disregarded, equivalent_to_unit)
                        )

                    for survey in locked_surveys:
                        if survey.closed_at is None:
                            continue
                        for (
                            item_unit,
                            manually_disregarded,
                            equivalent_to_unit,
                        ) in decisions_by_procurement.get(survey.procurement_id, ()):
                            before_calc = candidate_calculation_price(
                                before_candidate,
                                item_unit,
                                decision=ScreeningDecision.Decision.ACCEPT,
                                manually_disregarded=manually_disregarded,
                                equivalent_to_unit=equivalent_to_unit,
                            )
                            after_calc = candidate_calculation_price(
                                after_candidate,
                                item_unit,
                                decision=ScreeningDecision.Decision.ACCEPT,
                                manually_disregarded=manually_disregarded,
                                equivalent_to_unit=equivalent_to_unit,
                            )
                            if before_calc != after_calc:
                                cls.advance_closing(survey.procurement_id, at=now)
                                break
                # Reflect the price in memory only after the transaction has committed.
                public_item.awarded_unit_price = locked_item.awarded_unit_price
                return
            except _LockOrderRetry:
                continue


def lock_price_survey_for_item_writes(procurement_id: int) -> None:
    """Lock the survey row before an item write, when a survey exists.

    Closing builds its item list while holding this same lock, so item writes and closing
    run one after the other. Call inside a transaction.
    """
    PriceSurvey.objects.select_for_update().filter(procurement_id=procurement_id).first()


IMMUTABLE_ISSUED_MAP_MESSAGE = (
    "Mapa de cotação emitido é somente de inclusão: alteração e exclusão são recusadas. "
    "Para mudar os dados, emita uma nova versão."
)


class ImmutableIssuedQuotationMapError(RuntimeError):
    """Raised when code tries to change or remove an issued quotation map."""


class IssuedQuotationMap(models.Model):
    """Append-only snapshot of a quotation map issued for a procurement.

    The trigger from migration 0005 refuses UPDATE and DELETE, not TRUNCATE, and the database
    owner can remove it; the app refuses save() and delete() as well.
    """

    procurement = models.ForeignKey(
        Procurement,
        on_delete=models.PROTECT,
        related_name="issued_quotation_maps",
    )
    version = models.PositiveIntegerField()
    issued_at = models.DateTimeField()
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_quotation_maps",
    )
    research_responsible = models.CharField(max_length=200)
    canonical_form_name = models.CharField(max_length=64)
    canonical_form_version = models.PositiveSmallIntegerField()
    canonical_text = models.TextField()
    canonical_sha256 = models.CharField(max_length=64)
    calculation_fingerprint = models.CharField(max_length=64)
    pdf_bytes = models.BinaryField()
    pdf_sha256 = models.CharField(max_length=64)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["procurement", "version"],
                name="unique_issued_quotation_map_version",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="valid_issued_quotation_map_version",
            ),
        ]

    def __str__(self) -> str:
        return f"IssuedQuotationMap procurement={self.procurement_id} version={self.version}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        # Django clears _state.adding after the first insert, so any later save is an update.
        if not self._state.adding:
            raise ImmutableIssuedQuotationMapError(IMMUTABLE_ISSUED_MAP_MESSAGE)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ImmutableIssuedQuotationMapError(IMMUTABLE_ISSUED_MAP_MESSAGE)


class SignedQuotationMap(models.Model):
    """Append-only copy of an issued map signed with the certificate of the person (RF27).

    The issued version never changes. A new signed file goes beside the older ones, and the last
    one counts.
    """

    issued_map = models.ForeignKey(
        IssuedQuotationMap,
        on_delete=models.PROTECT,
        related_name="signed_copies",
    )
    pdf_bytes = models.BinaryField()
    pdf_sha256 = models.CharField(max_length=64)
    received_at = models.DateTimeField(auto_now_add=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="signed_quotation_maps",
    )

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"SignedQuotationMap issued_map={self.issued_map_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ImmutableIssuedQuotationMapError(IMMUTABLE_ISSUED_MAP_MESSAGE)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ImmutableIssuedQuotationMapError(IMMUTABLE_ISSUED_MAP_MESSAGE)


class QuotationMapTimestamp(models.Model):
    """OpenTimestamps proof of one issued quotation map.

    Not append-only: the proof gains its Bitcoin attestation after issuance, so the row is updated.
    A row exists only once a calendar has accepted the digest; no row means the stamp is pending.
    """

    issued_map = models.OneToOneField(
        IssuedQuotationMap,
        on_delete=models.PROTECT,
        related_name="timestamp",
    )
    proof = models.BinaryField()
    sent_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    block_height = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(confirmed_at__isnull=True, block_height__isnull=True)
                    | models.Q(confirmed_at__isnull=False, block_height__isnull=False)
                ),
                name="quotation_map_timestamp_confirmed_together",
            ),
        ]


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
        with transaction.atomic():
            survey = (
                PriceSurvey.objects.select_for_update()
                .filter(procurement_id=item.procurement_id)
                .values("estimation_method", "closed_at")
                .first()
            )
            before_item_method = (
                cls.objects.select_for_update()
                .filter(item=item)
                .values_list("estimation_method", flat=True)
                .first()
            ) or ""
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
            if (
                survey is not None
                and survey["closed_at"] is not None
                and _effective_method_changed(
                    survey["estimation_method"],
                    before_item_method,
                    survey["estimation_method"],
                    estimation_method,
                )
            ):
                PriceSurvey.advance_closing(item.procurement_id, at=now)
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


SCREENING_AUDIT_IMMUTABLE_MESSAGE = (
    "Registro da triagem é somente de inclusão: alteração e exclusão são recusadas."
)


class ImmutableScreeningAuditError(RuntimeError):
    """Raised when code tries to change or remove a screening presentation or decision event."""


class ScreeningPresentation(models.Model):
    """Append-only record of one list the screening page showed to one user.

    `candidates` keeps the shown order: position, candidate id, similarity, comparability band,
    price and its kind, unit, quantity, agency, date, description, provenance and the proximity to
    the expected price, as the screen showed it. Decimal values are stored as text in canonical
    form (exact, no trailing zeros). `expected_price` is the exact decimal the operator typed; only
    this table holds it, because it can be a sealed budget.

    `expected_price_given` and `expected_price` describe three kinds of row. A row written now
    has both: `True` and its number, or `False` and no number. A row written before migration 0011
    has the flag but no number, because the number was never stored: `True` and no
    `expected_price`. The flag is kept for that reason and is never repaired.

    `awarded_only` tells whether the filter was on. A row written before migration 0013 has no
    value there, because it was never stored. The page is in the positions of `candidates`.

    `place` is the key of `ingestion.places.PLACES`, empty without that filter, and `price_min` and
    `price_max` are exact decimals as text, null without that end. A row written before migration
    0015 has null in the three. Like the expected price, the range can tell a sealed budget, and it
    is stored only here.

    `unit_filter` is "" without that filter, `"item"` for the unit of the item, or a key of
    `ingestion.unit_manifest.UNIT_MANIFEST`; `qty_min` and `qty_max` are exact decimals as text,
    null without that end. A row written before migration 0016 has null in the three.

    The rule for writing a row (only when the list differs from the user's last one for the item)
    lives in `pricing.screening_audit`; the database refuses UPDATE and DELETE.
    """

    item = models.ForeignKey(
        RequestedItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="screening_presentations",
    )
    recorded_item_id = models.PositiveBigIntegerField()
    item_short_description = models.CharField(max_length=255, blank=True, default="")
    item_description = models.TextField(blank=True, default="")
    item_unit = models.CharField(max_length=50, blank=True, default="")
    presented_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="screening_presentations",
    )
    presented_at = models.DateTimeField(auto_now_add=True)
    query_text = models.TextField()
    is_item_text = models.BooleanField(default=True)
    expected_price_given = models.BooleanField(default=False)
    expected_price = models.TextField(null=True, blank=True)
    window_start = models.DateField()
    window_end = models.DateField()
    corpus_collection = models.CharField(max_length=200, blank=True, default="")
    corpus_first_date = models.DateField(null=True, blank=True)
    corpus_last_date = models.DateField(null=True, blank=True)
    corpus_indexed_count = models.PositiveIntegerField(null=True, blank=True)
    corpus_partial_warned = models.BooleanField(default=False)
    outcome = models.CharField(max_length=32)
    pncp_failure_count = models.PositiveIntegerField(default=0)
    awarded_only = models.BooleanField(null=True, blank=True)
    place = models.CharField(max_length=32, null=True, blank=True)
    price_min = models.TextField(null=True, blank=True)
    price_max = models.TextField(null=True, blank=True)
    unit_filter = models.CharField(max_length=50, null=True, blank=True)
    qty_min = models.TextField(null=True, blank=True)
    qty_max = models.TextField(null=True, blank=True)
    candidates = models.JSONField(default=list)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        ref = self.item_id if self.item_id is not None else self.recorded_item_id
        return f"ScreeningPresentation item={ref} by={self.presented_to_id}: {self.outcome}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        # Django clears _state.adding after the first insert, so any later save is an update.
        if not self._state.adding:
            raise ImmutableScreeningAuditError(SCREENING_AUDIT_IMMUTABLE_MESSAGE)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ImmutableScreeningAuditError(SCREENING_AUDIT_IMMUTABLE_MESSAGE)


class _ScreeningDecisionAction(models.TextChoices):
    ACCEPT = "accept", "Aceitar"
    REJECT = "reject", "Descartar"
    DISREGARD = "disregard", "Desconsiderar"
    RESTORE = "restore", "Voltar a considerar"
    CONFIRM_UNIT = "confirm_unit", "Confirmar unidade equivalente"
    WITHDRAW_UNIT = "withdraw_unit", "Desfazer a equivalência"


class ScreeningDecisionEvent(models.Model):
    """Append-only record of one change of a candidate's screening decision.

    Written in the same transaction as the `ScreeningDecision` change, by
    `pricing.screening_audit.change_screening_decision` only. `presentation` is the latest
    presentation of the item, by the same user, that listed the candidate, or None.
    """

    Action = _ScreeningDecisionAction

    item = models.ForeignKey(
        RequestedItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="screening_decision_events",
    )
    recorded_item_id = models.PositiveBigIntegerField()
    item_short_description = models.CharField(max_length=255, blank=True, default="")
    item_description = models.TextField(blank=True, default="")
    candidate_id = models.PositiveBigIntegerField()
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="screening_decision_events",
    )
    decided_at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=16, choices=Action.choices)
    justification = models.TextField(blank=True, default="")
    presentation = models.ForeignKey(
        ScreeningPresentation,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="decision_events",
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(action__in=_ScreeningDecisionAction.values),
                name="valid_screening_decision_event_action",
            ),
        ]

    def __str__(self) -> str:
        ref = self.item_id if self.item_id is not None else self.recorded_item_id
        return f"ScreeningDecisionEvent item={ref} candidate={self.candidate_id}: {self.action}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        # Django clears _state.adding after the first insert, so any later save is an update.
        if not self._state.adding:
            raise ImmutableScreeningAuditError(SCREENING_AUDIT_IMMUTABLE_MESSAGE)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ImmutableScreeningAuditError(SCREENING_AUDIT_IMMUTABLE_MESSAGE)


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
    # The unit of the item when the operator confirmed that this price, in another unit, is the
    # same package. It counts only while the item keeps that unit (see `confirm_unit`).
    # db_default: a decision written by code from before this column still stores (as "").
    equivalent_to_unit = models.CharField(max_length=50, blank=True, default="", db_default="")
    unit_equivalence_justification = models.TextField(blank=True, default="", db_default="")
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
                condition=models.Q(equivalent_to_unit="", unit_equivalence_justification="")
                | (
                    models.Q(decision=_ScreeningDecisionChoice.ACCEPT)
                    & ~models.Q(equivalent_to_unit="")
                    & ~models.Q(unit_equivalence_justification__regex=r"^\s*$")
                ),
                name="valid_unit_equivalence",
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
            update_fields.extend(
                [
                    "manually_disregarded",
                    "disregard_justification",
                    "equivalent_to_unit",
                    "unit_equivalence_justification",
                ]
            )

        with transaction.atomic():
            survey = (
                PriceSurvey.objects.select_for_update()
                .filter(procurement_id=item.procurement_id)
                .values("closed_at")
                .first()
            )
            prior = (
                cls.objects.select_for_update()
                .filter(item=item, candidate_id=candidate_id)
                .values("decision", "manually_disregarded", "equivalent_to_unit")
                .first()
            )
            before_decision = prior["decision"] if prior is not None else None
            before_disregarded = prior["manually_disregarded"] if prior is not None else False
            before_equivalent = prior["equivalent_to_unit"] if prior is not None else ""
            after_disregarded = (
                before_disregarded
                if (decision == cls.Decision.ACCEPT and prior is not None)
                else False
            )
            # Rejecting the price clears the confirmation; accepting it again asks again.
            after_equivalent = (
                before_equivalent if (decision == cls.Decision.ACCEPT and prior is not None) else ""
            )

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
                        equivalent_to_unit="",
                        unit_equivalence_justification="",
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

            if survey is not None and survey["closed_at"] is not None:
                candidate = _resolve_candidate(candidate_id, item_id=item.id, lock_public_item=True)
                before_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=before_decision,
                    manually_disregarded=before_disregarded,
                    equivalent_to_unit=before_equivalent,
                )
                after_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=decision,
                    manually_disregarded=after_disregarded,
                    equivalent_to_unit=after_equivalent,
                )
                if before_price != after_price:
                    PriceSurvey.advance_closing(item.procurement_id, at=now)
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
        with transaction.atomic():
            survey = (
                PriceSurvey.objects.select_for_update()
                .filter(procurement_id=item.procurement_id)
                .values("closed_at")
                .first()
            )
            prior = (
                cls.objects.select_for_update()
                .filter(
                    item=item,
                    candidate_id=candidate_id,
                    decision=cls.Decision.ACCEPT,
                )
                .values("manually_disregarded", "equivalent_to_unit")
                .first()
            )
            if prior is None:
                raise ValueError("Only accepted candidates can be manually disregarded.")
            cls.objects.filter(
                item=item,
                candidate_id=candidate_id,
                decision=cls.Decision.ACCEPT,
            ).update(
                manually_disregarded=True,
                disregard_justification=cleaned,
                updated_at=now,
            )
            if survey is not None and survey["closed_at"] is not None:
                candidate = _resolve_candidate(candidate_id, item_id=item.id, lock_public_item=True)
                before_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=cls.Decision.ACCEPT,
                    manually_disregarded=prior["manually_disregarded"],
                    equivalent_to_unit=prior["equivalent_to_unit"],
                )
                after_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=cls.Decision.ACCEPT,
                    manually_disregarded=True,
                    equivalent_to_unit=prior["equivalent_to_unit"],
                )
                if before_price != after_price:
                    PriceSurvey.advance_closing(item.procurement_id, at=now)
        return cls.objects.get(item=item, candidate_id=candidate_id)

    @classmethod
    def restore_disregarded(
        cls,
        item: RequestedItem,
        candidate_id: int,
    ) -> ScreeningDecision:
        now = timezone.now()
        with transaction.atomic():
            survey = (
                PriceSurvey.objects.select_for_update()
                .filter(procurement_id=item.procurement_id)
                .values("closed_at")
                .first()
            )
            prior = (
                cls.objects.select_for_update()
                .filter(
                    item=item,
                    candidate_id=candidate_id,
                    decision=cls.Decision.ACCEPT,
                )
                .values("manually_disregarded", "equivalent_to_unit")
                .first()
            )
            if prior is None:
                raise ValueError("Only accepted candidates can be restored.")
            cls.objects.filter(
                item=item,
                candidate_id=candidate_id,
                decision=cls.Decision.ACCEPT,
            ).update(
                manually_disregarded=False,
                disregard_justification="",
                updated_at=now,
            )
            if survey is not None and survey["closed_at"] is not None:
                candidate = _resolve_candidate(candidate_id, item_id=item.id, lock_public_item=True)
                before_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=cls.Decision.ACCEPT,
                    manually_disregarded=prior["manually_disregarded"],
                    equivalent_to_unit=prior["equivalent_to_unit"],
                )
                after_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=cls.Decision.ACCEPT,
                    manually_disregarded=False,
                    equivalent_to_unit=prior["equivalent_to_unit"],
                )
                if before_price != after_price:
                    PriceSurvey.advance_closing(item.procurement_id, at=now)
        return cls.objects.get(item=item, candidate_id=candidate_id)

    @classmethod
    def confirm_unit(
        cls,
        item: RequestedItem,
        candidate_id: int,
        justification: str,
    ) -> ScreeningDecision:
        """Confirm that an accepted price in another unit is the same package as the item's.

        Refused when the price is not accepted, when its unit already matches the item's, or when
        it has no awarded price to confirm (an estimate, a secret budget or none).
        """
        cleaned = (justification or "").strip()
        if not cleaned:
            raise ValueError("Unit equivalence justification is required.")
        now = timezone.now()
        with transaction.atomic():
            survey = (
                PriceSurvey.objects.select_for_update()
                .filter(procurement_id=item.procurement_id)
                .values("closed_at")
                .first()
            )
            prior = (
                cls.objects.select_for_update()
                .filter(item=item, candidate_id=candidate_id, decision=cls.Decision.ACCEPT)
                .values("manually_disregarded", "equivalent_to_unit")
                .first()
            )
            if prior is None:
                raise ValueError("Only accepted candidates can be confirmed as the same unit.")
            candidate = _resolve_candidate(candidate_id, item_id=item.id, lock_public_item=True)
            if candidate is None or candidate.usable_calculation_price is None:
                raise ValueError("Only an awarded price can be confirmed as the same unit.")
            if pricing_units_match(candidate.unit, item.unit):
                raise ValueError("The unit of this price already matches the item's.")
            before_price = candidate_calculation_price(
                candidate,
                item.unit,
                decision=cls.Decision.ACCEPT,
                manually_disregarded=prior["manually_disregarded"],
                equivalent_to_unit=prior["equivalent_to_unit"],
            )
            cls.objects.filter(
                item=item, candidate_id=candidate_id, decision=cls.Decision.ACCEPT
            ).update(
                equivalent_to_unit=item.unit,
                unit_equivalence_justification=cleaned,
                updated_at=now,
            )
            if survey is not None and survey["closed_at"] is not None:
                after_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=cls.Decision.ACCEPT,
                    manually_disregarded=prior["manually_disregarded"],
                    equivalent_to_unit=item.unit,
                )
                if before_price != after_price:
                    PriceSurvey.advance_closing(item.procurement_id, at=now)
        return cls.objects.get(item=item, candidate_id=candidate_id)

    @classmethod
    def withdraw_unit(
        cls,
        item: RequestedItem,
        candidate_id: int,
    ) -> ScreeningDecision:
        """Take back a unit confirmation, so the price is out of the calculation again."""
        now = timezone.now()
        with transaction.atomic():
            survey = (
                PriceSurvey.objects.select_for_update()
                .filter(procurement_id=item.procurement_id)
                .values("closed_at")
                .first()
            )
            prior = (
                cls.objects.select_for_update()
                .filter(item=item, candidate_id=candidate_id, decision=cls.Decision.ACCEPT)
                .values("manually_disregarded", "equivalent_to_unit")
                .first()
            )
            if prior is None:
                raise ValueError("Only accepted candidates can lose a unit confirmation.")
            cls.objects.filter(
                item=item, candidate_id=candidate_id, decision=cls.Decision.ACCEPT
            ).update(
                equivalent_to_unit="",
                unit_equivalence_justification="",
                updated_at=now,
            )
            if (
                survey is not None
                and survey["closed_at"] is not None
                and prior["equivalent_to_unit"]
            ):
                candidate = _resolve_candidate(candidate_id, item_id=item.id, lock_public_item=True)
                before_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=cls.Decision.ACCEPT,
                    manually_disregarded=prior["manually_disregarded"],
                    equivalent_to_unit=prior["equivalent_to_unit"],
                )
                after_price = candidate_calculation_price(
                    candidate,
                    item.unit,
                    decision=cls.Decision.ACCEPT,
                    manually_disregarded=prior["manually_disregarded"],
                    equivalent_to_unit="",
                )
                if before_price != after_price:
                    PriceSurvey.advance_closing(item.procurement_id, at=now)
        return cls.objects.get(item=item, candidate_id=candidate_id)
