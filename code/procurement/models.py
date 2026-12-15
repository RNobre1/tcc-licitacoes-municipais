from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from ingestion.unit_manifest import UNIT_MANIFEST


def validate_unit_key(value: str) -> None:
    if value not in UNIT_MANIFEST:
        raise ValidationError(
            "Selecione uma unidade de fornecimento válida.",
            code="invalid_choice",
        )


class Procurement(models.Model):
    title = models.CharField(max_length=500)
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        super().clean()
        if not (self.title or "").strip():
            raise ValidationError({"title": "O objeto do processo é obrigatório."})

    @property
    def items(self) -> list[RequestedItem]:
        return list(self.requested_items.all())


class RequestedItem(models.Model):
    procurement = models.ForeignKey(
        Procurement,
        on_delete=models.CASCADE,
        related_name="requested_items",
    )
    short_description = models.CharField(max_length=255, blank=True, default="")
    description = models.TextField()
    quantity = models.DecimalField(
        max_digits=24,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
    )
    unit = models.CharField(max_length=50, validators=[validate_unit_key])
    requesting_department = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.short_description or self.description[:50]

    def clean(self) -> None:
        super().clean()
        if not (self.description or "").strip():
            raise ValidationError({"description": "A descrição completa é obrigatória."})
        if self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "A quantidade deve ser maior que zero."})
