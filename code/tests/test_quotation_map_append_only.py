import pytest
from django.db import DatabaseError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from pricing.models import ImmutableIssuedQuotationMapError, IssuedQuotationMap
from procurement.models import Procurement

pytestmark = pytest.mark.django_db

RESPONSIBLE = "Servidora Fictícia — Chefe de Compras"


@pytest.fixture
def issuer(django_user_model):
    return django_user_model.objects.create_user(username="servidora-ficticia")


@pytest.fixture
def procurement():
    return Procurement.objects.create(title="Processo sintético de teste")


def _issue(procurement: Procurement, issuer, version: int = 1) -> IssuedQuotationMap:
    return IssuedQuotationMap.objects.create(
        procurement=procurement,
        version=version,
        issued_at=timezone.now(),
        issued_by=issuer,
        research_responsible=RESPONSIBLE,
        canonical_form_name="mapa-de-cotacao",
        canonical_form_version=1,
        canonical_text='{"forma":"mapa-de-cotacao","versao":1}',
        canonical_sha256="a" * 64,
        calculation_fingerprint="b" * 64,
        pdf_bytes=b"%PDF-1.7 synthetic",
        pdf_sha256="c" * 64,
    )


def test_issued_map_refuses_save_of_existing_row_in_python(procurement, issuer):
    issued = _issue(procurement, issuer)
    issued.research_responsible = "Outra pessoa"

    with pytest.raises(ImmutableIssuedQuotationMapError):
        issued.save()

    assert IssuedQuotationMap.objects.get(pk=issued.pk).research_responsible == RESPONSIBLE


def test_issued_map_refuses_delete_in_python(procurement, issuer):
    issued = _issue(procurement, issuer)

    with pytest.raises(ImmutableIssuedQuotationMapError):
        issued.delete()

    assert IssuedQuotationMap.objects.filter(pk=issued.pk).exists()


def test_database_trigger_refuses_update_sql(procurement, issuer):
    issued = _issue(procurement, issuer)

    with pytest.raises(DatabaseError, match="somente de inclusão"), transaction.atomic():
        IssuedQuotationMap.objects.filter(pk=issued.pk).update(research_responsible="Outra")

    assert IssuedQuotationMap.objects.get(pk=issued.pk).research_responsible == RESPONSIBLE


def test_database_trigger_refuses_delete_sql(procurement, issuer):
    issued = _issue(procurement, issuer)

    with pytest.raises(DatabaseError, match="somente de inclusão"), transaction.atomic():
        IssuedQuotationMap.objects.filter(pk=issued.pk).delete()

    assert IssuedQuotationMap.objects.filter(pk=issued.pk).exists()


def test_issued_map_protects_its_procurement_and_issuer(procurement, issuer):
    _issue(procurement, issuer)

    with pytest.raises(ProtectedError):
        procurement.delete()
    with pytest.raises(ProtectedError):
        issuer.delete()
