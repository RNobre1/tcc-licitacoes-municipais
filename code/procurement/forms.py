from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from config.numbers import BRAZILIAN_NUMBER_HINT, parse_brazilian_decimal
from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import unit_label_sort_key
from pricing.formatting import format_decimal
from procurement.models import QUANTITY_LIMIT, Procurement, RequestedItem

# Derived from the maximum item description length in the evaluation set's ground truth,
# rounded up to the next multiple of 100. Advises without blocking submission.
LONG_DESCRIPTION_WARNING_LENGTH = 600
LONG_DESCRIPTION_WARNING_MESSAGE = (
    f"Descrição longa (acima de {LONG_DESCRIPTION_WARNING_LENGTH} caracteres): "
    "o envio continua permitido, mas textos muito longos podem dificultar a busca."
)


def is_long_description(text: str | None) -> bool:
    return len((text or "").strip()) > LONG_DESCRIPTION_WARNING_LENGTH


def get_unit_choices() -> list[tuple[str, str]]:
    return [
        (key, spec.display_name)
        for key, spec in sorted(
            UNIT_MANIFEST.items(),
            key=lambda pair: unit_label_sort_key(pair[1].display_name),
        )
    ]


class PtBrQuantityField(forms.Field):
    widget = forms.TextInput(attrs={"inputmode": "decimal"})

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("error_messages", {"required": "Informe a quantidade."})
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if isinstance(value, Decimal):
            return format_decimal(value)
        return value

    def to_python(self, value) -> Decimal | None:
        if value in self.empty_values:
            return None
        if not str(value).strip():
            return None
        decimal_value = parse_brazilian_decimal(value)
        if decimal_value is None:
            raise ValidationError(
                f"Informe uma quantidade válida: {BRAZILIAN_NUMBER_HINT}.",
                code="invalid",
            )
        if decimal_value <= 0:
            raise ValidationError("A quantidade deve ser maior que zero.", code="min_value")

        exponent = decimal_value.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -4:
            raise ValidationError(
                "Informe a quantidade com no máximo 4 casas decimais.",
                code="max_decimal_places",
            )
        if len(decimal_value.as_tuple().digits) > 24:
            raise ValidationError(
                "A quantidade excede o limite de dígitos permitido.",
                code="max_digits",
            )
        return decimal_value


class ProcurementForm(forms.ModelForm):
    title = forms.CharField(
        label="Objeto do processo",
        max_length=500,
        error_messages={"required": "Informe o objeto do processo."},
        widget=forms.TextInput(),
    )

    class Meta:
        model = Procurement
        fields = ["title"]

    def clean_title(self) -> str:
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise ValidationError("Informe o objeto do processo.")
        return title


class RequestedItemForm(forms.ModelForm):
    short_description = forms.CharField(
        label="Nome do item (opcional)",
        max_length=255,
        required=False,
        widget=forms.TextInput(),
    )
    description = forms.CharField(
        label="Descrição completa",
        required=True,
        error_messages={"required": "Informe a descrição completa do item."},
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "data-long-description-limit": str(LONG_DESCRIPTION_WARNING_LENGTH),
                "data-long-description-message": LONG_DESCRIPTION_WARNING_MESSAGE,
            }
        ),
    )
    quantity = PtBrQuantityField(label="Quantidade", required=True)
    unit = forms.ChoiceField(
        label="Unidade de fornecimento",
        choices=[],
        required=True,
        error_messages={
            "required": "Selecione uma unidade de fornecimento.",
            "invalid_choice": "Selecione uma unidade de fornecimento válida.",
        },
    )
    requesting_department = forms.CharField(
        label="Secretaria demandante (opcional)",
        max_length=255,
        required=False,
        widget=forms.TextInput(),
    )

    class Meta:
        model = RequestedItem
        fields = [
            "short_description",
            "description",
            "quantity",
            "unit",
            "requesting_department",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit"].choices = [("", "Selecione a unidade"), *get_unit_choices()]
        # A consolidated item has one quantity for each department, and its own is their sum.
        self._shares = {
            f"share_{share.pk}": share
            for share in (self.instance.department_shares if self.instance.pk else ())
        }
        if self._shares:
            del self.fields["quantity"], self.fields["requesting_department"]
            for name, share in self._shares.items():
                self.fields[name] = PtBrQuantityField(
                    label=f"Quantidade, {share.label}", initial=share.quantity
                )

    def clean(self) -> dict:
        cleaned = super().clean()
        quantities = [cleaned.get(name) for name in self._shares]
        if quantities and None not in quantities and sum(quantities) >= QUANTITY_LIMIT:
            self.add_error(next(iter(self._shares)), "A soma das quantidades excede o limite.")
        return cleaned

    def save(self, commit: bool = True) -> RequestedItem:
        for name, share in self._shares.items():
            share.quantity = self.cleaned_data[name]
        if self._shares:
            self.instance.quantity = sum(share.quantity for share in self._shares.values())
        item = super().save(commit)
        for share in self._shares.values():
            share.save(update_fields=["quantity"])
        return item

    def focus_first_error(self) -> None:
        """Mark the first field with an error for autofocus, so the browser shows it."""
        first_error = next((name for name in self.errors if name in self.fields), None)
        if first_error is not None:
            self.fields[first_error].widget.attrs["autofocus"] = True

    @property
    def long_description_warning(self) -> str | None:
        if is_long_description(self["description"].value()):
            return LONG_DESCRIPTION_WARNING_MESSAGE
        return None

    def clean_short_description(self) -> str:
        return (self.cleaned_data.get("short_description") or "").strip()

    def clean_description(self) -> str:
        description = (self.cleaned_data.get("description") or "").strip()
        if not description:
            raise ValidationError("Informe a descrição completa do item.")
        return description

    def clean_requesting_department(self) -> str:
        return (self.cleaned_data.get("requesting_department") or "").strip()
