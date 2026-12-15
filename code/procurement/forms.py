from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import ValidationError

from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import unit_label_sort_key
from pricing.formatting import format_decimal
from procurement.models import Procurement, RequestedItem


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
        raw = str(value).strip()
        if not raw:
            return None
        if "," in raw and "." in raw:
            raise ValidationError(
                "Informe uma quantidade numérica válida, sem separador de milhar.",
                code="invalid",
            )
        if raw.count(",") > 1 or raw.count(".") > 1:
            raise ValidationError("Informe uma quantidade numérica válida.", code="invalid")

        normalized = raw.replace(",", ".")
        try:
            decimal_value = Decimal(normalized)
        except InvalidOperation as exc:
            raise ValidationError(
                "Informe uma quantidade numérica válida.", code="invalid"
            ) from exc

        if not decimal_value.is_finite():
            raise ValidationError("Informe uma quantidade numérica válida.", code="invalid")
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
        widget=forms.Textarea(attrs={"rows": 3}),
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

    def clean_short_description(self) -> str:
        return (self.cleaned_data.get("short_description") or "").strip()

    def clean_description(self) -> str:
        description = (self.cleaned_data.get("description") or "").strip()
        if not description:
            raise ValidationError("Informe a descrição completa do item.")
        return description

    def clean_requesting_department(self) -> str:
        return (self.cleaned_data.get("requesting_department") or "").strip()
