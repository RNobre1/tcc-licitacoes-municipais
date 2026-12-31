"""The map signed with the certificate of the person: kept beside the version it belongs to."""

import time

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import ProgrammingError, transaction
from django.urls import reverse
from quotation_map_factories import closed_procurement
from signed_pdf_files import signed_copy

from pricing import issuance
from pricing.models import (
    ImmutableIssuedQuotationMapError,
    IssuedQuotationMap,
    SignedQuotationMap,
)
from pricing.signed_map import SignedMapRefused, check_signed_map

PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


@pytest.fixture(autouse=True)
def _signature_on(settings):
    """These tests cover the signature itself, so they run with it on (off by default)."""
    settings.QUOTATION_MAP_SIGNING_ENABLED = True


# What is accepted


@pytest.mark.parametrize("algorithm", ["sha1", "sha256", "sha384", "sha512"])
def test_the_issued_file_with_a_signature_on_top_is_accepted(algorithm):
    check_signed_map(signed_copy(PDF, algorithm=algorithm), PDF)


def test_a_second_signature_or_a_time_stamp_after_it_is_accepted():
    check_signed_map(signed_copy(signed_copy(PDF)), PDF)


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"", "não é um PDF"),
        (b"PK\x03\x04 planilha", "não é um PDF"),
        (PDF, "ainda não tem assinatura"),
        (PDF + b"\n% uma nota qualquer\n%%EOF\n", "ainda não tem assinatura"),
        (signed_copy(PDF.replace(b"1.7", b"1.4")), "não é esta versão do mapa"),
        (signed_copy(PDF, tampered=True), "não corresponde ao conteúdo"),
        (signed_copy(PDF).replace(b"/ByteRange [0 ", b"/ByteRange [9 "), "não corresponde"),
    ],
)
def test_any_other_file_is_refused_with_the_reason(content, reason):
    with pytest.raises(SignedMapRefused, match=reason):
        check_signed_map(content, PDF)


def test_a_forged_file_is_refused_without_trouble():
    number = b"9" * 5000
    huge = PDF + b"/ByteRange [0 " + number + b" 1 1]"
    many = PDF + b"/ByteRange [0 100 200 300]\n" * 20000

    for content in (huge, many):
        started = time.perf_counter()
        with pytest.raises(SignedMapRefused):
            check_signed_map(content, PDF)
        assert time.perf_counter() - started < 1


def test_a_signature_that_leaves_part_of_the_map_out_is_refused():
    """The signed part has to reach the end of the issued file, or something could be hidden."""
    signed = signed_copy(PDF)
    short = signed_copy(PDF[:20])
    assert short.startswith(PDF[:20])

    with pytest.raises(SignedMapRefused):
        check_signed_map(PDF + short[20:], PDF)
    check_signed_map(signed, PDF)


# Keeping it


@pytest.fixture
def issued(django_user_model) -> IssuedQuotationMap:
    return issuance.issue_quotation_map(
        closed_procurement().id,
        user=django_user_model.objects.create(username="emissor"),
        research_responsible="Responsável Fictício",
        render_pdf=lambda document: PDF,
    )


def _send(client, issued, content=None):
    data = {}
    if content is not None:
        data["signed_pdf"] = SimpleUploadedFile("mapa.pdf", content, content_type="application/pdf")
    return client.post(
        reverse("pricing:signed_quotation_map", args=[issued.procurement_id, issued.version]), data
    )


def _page(client, issued) -> str:
    return client.get(reverse("procurement:detail", args=[issued.procurement_id])).content.decode()


@pytest.mark.django_db
def test_the_signed_file_is_kept_and_can_be_downloaded_as_it_came(logged_in_client, issued):
    signed = signed_copy(PDF)
    url = reverse(
        "pricing:quotation_map_download", args=[issued.procurement_id, issued.version, "assinado"]
    )
    assert logged_in_client.get(url).status_code == 404
    assert url not in _page(logged_in_client, issued)

    response = _send(logged_in_client, issued, signed)

    assert response.status_code == 302
    assert response.url.endswith(f"/procurements/{issued.procurement_id}/#quotation-map")
    kept = SignedQuotationMap.objects.get()
    assert (kept.issued_map, bytes(kept.pdf_bytes)) == (issued, signed)
    page = _page(logged_in_client, issued)
    assert f'<a href="{url}"' in page
    # The system does not check who signed, nor what else the file has: the page says where to.
    assert "PDF assinado, guardado em" in page
    assert "Para conferir a assinatura" in page
    assert 'href="https://validar.iti.gov.br"' in page
    download = logged_in_client.get(url)
    assert download.content == signed
    assert download["Content-Type"] == "application/pdf"
    assert download["Content-Disposition"] == (
        f'attachment; filename="mapa-de-cotacao-{issued.procurement_id}-v1-assinado.pdf"'
    )
    issued.refresh_from_db()
    assert bytes(issued.pdf_bytes) == PDF


@pytest.mark.django_db
def test_the_last_signed_file_is_the_one_that_counts(logged_in_client, issued):
    second = signed_copy(PDF, algorithm="sha512")
    _send(logged_in_client, issued, signed_copy(PDF))
    _send(logged_in_client, issued, second)

    url = reverse(
        "pricing:quotation_map_download", args=[issued.procurement_id, issued.version, "assinado"]
    )
    assert logged_in_client.get(url).content == second
    assert SignedQuotationMap.objects.count() == 2


@pytest.mark.django_db
def test_the_same_file_sent_twice_is_kept_once(logged_in_client, issued):
    for _ in range(2):
        assert _send(logged_in_client, issued, signed_copy(PDF)).status_code == 302

    assert SignedQuotationMap.objects.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("content", "reason"),
    [(None, "Escolha o PDF assinado"), (PDF, "ainda não tem assinatura digital")],
)
def test_a_refused_file_says_why_and_nothing_is_kept(logged_in_client, issued, content, reason):
    response = _send(logged_in_client, issued, content)

    assert response.status_code == 400
    assert reason in response.content.decode()
    assert not SignedQuotationMap.objects.exists()


@pytest.mark.django_db
def test_a_signed_file_is_never_changed_or_removed(logged_in_client, issued):
    _send(logged_in_client, issued, signed_copy(PDF))
    kept = SignedQuotationMap.objects.get()

    with pytest.raises(ImmutableIssuedQuotationMapError):
        kept.save()
    with pytest.raises(ImmutableIssuedQuotationMapError):
        kept.delete()
    with pytest.raises(ProgrammingError), transaction.atomic():
        SignedQuotationMap.objects.update(pdf_sha256="0" * 64)


@pytest.mark.enforce_login
@pytest.mark.django_db
def test_only_a_person_who_is_logged_in_sends_a_signed_file(client, issued):
    response = _send(client, issued, signed_copy(PDF))

    assert response.status_code == 302
    assert reverse("login") in response.url
    assert not SignedQuotationMap.objects.exists()


@pytest.mark.django_db
def test_the_page_offers_the_signature_for_the_latest_version_only(client, issued):
    second = issuance.issue_quotation_map(
        issued.procurement_id,
        user=issued.issued_by,
        research_responsible="Responsável Fictício",
        render_pdf=lambda document: PDF,
    )

    page = _page(client, issued)

    urls = [
        reverse("pricing:signed_quotation_map", args=[issued.procurement_id, record.version])
        for record in (issued, second)
    ]
    assert page.count("data-sign-map") == 1
    assert urls[0] not in page
    assert urls[1] in page
    assert "Assinar com o certificado digital" in page
    assert "js/sign_map" in page
