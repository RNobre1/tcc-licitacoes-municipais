import datetime
import itertools
from decimal import Decimal

from ingestion.models import PublicItem, RawRecord
from pricing.estimation import EstimationMethod
from pricing.models import PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem


def create_public_item_with_records(
    *,
    cnpj: str = "00000000000000",
    year: int = 2026,
    purchase_sequence: int = 1,
    item_number: int = 1,
    awarded_price: Decimal = Decimal("27.8000"),
    listing_payload: dict | None = None,
    single_purchase_payload: dict | None = None,
    items_payload: list | None = None,
    results_payload: list | None = None,
    pub_fetched_at: datetime.datetime | None = None,
    items_fetched_at: datetime.datetime | None = None,
    results_fetched_at: datetime.datetime | None = None,
    include_pub: bool = True,
    include_items: bool = True,
    include_results: bool = True,
) -> PublicItem:
    pi = PublicItem.objects.create(
        cnpj=cnpj,
        year=year,
        purchase_sequence=purchase_sequence,
        item_number=item_number,
        description="DEMO-Papel sulfite A4 75g/m2",
        unit="UNIDADE",
        unit_normalized="UNIDADE",
        quantity=Decimal("100.0000"),
        estimated_unit_price=Decimal("28.5000"),
        awarded_unit_price=awarded_price,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Prefeitura Fictícia A",
        agency_cnpj=cnpj,
        state="PA",
        modality=6,
        item_kind="product",
    )
    t_pub = pub_fetched_at or datetime.datetime(2026, 11, 2, 10, 0, tzinfo=datetime.UTC)
    t_items = items_fetched_at or datetime.datetime(2026, 11, 2, 10, 5, tzinfo=datetime.UTC)
    t_res = results_fetched_at or datetime.datetime(2026, 11, 2, 10, 10, tzinfo=datetime.UTC)

    control = f"{cnpj}-1-{purchase_sequence:06d}/{year}"

    if include_pub:
        if single_purchase_payload is not None:
            pub_rec = RawRecord.objects.create(
                endpoint=f"/api/consulta/v1/orgaos/{cnpj}/compras/{year}/{purchase_sequence}",
                params={},
                fetched_at=t_pub,
                payload=single_purchase_payload,
                status_code=200,
            )
        else:
            payload = listing_payload or {
                "data": [
                    {
                        "orgaoEntidade": {
                            "cnpj": cnpj,
                            "razaoSocial": "Prefeitura Fictícia A",
                        },
                        "anoCompra": year,
                        "sequencialCompra": purchase_sequence,
                        "numeroControlePNCP": control,
                        "dataPublicacaoPncp": "2026-11-01T08:30:00",
                        "modalidadeId": 6,
                        "unidadeOrgao": {
                            "nomeUnidade": "Secretaria Municipal de Administração Fictícia",
                            "municipioNome": "Município Fictício Alfa",
                            "ufSigla": "PA",
                        },
                    }
                ]
            }
            pub_rec = RawRecord.objects.create(
                endpoint="/api/consulta/v1/contratacoes/publicacao",
                params={"dataInicial": "20261101", "dataFinal": "20261101", "pagina": 1},
                fetched_at=t_pub,
                payload=payload,
                status_code=200,
            )
        pi.raw_records.add(pub_rec)

    if include_items:
        it_rec = RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/{year}/{purchase_sequence}/itens",
            params={"pagina": 1, "tamanhoPagina": 500},
            fetched_at=t_items,
            payload=items_payload
            if items_payload is not None
            else [
                {
                    "numeroItem": item_number,
                    "descricao": "DEMO-Papel sulfite A4 75g/m2 resma com 500 folhas",
                    "unidadeMedida": "RESMA",
                    "quantidade": 100.25,
                }
            ],
            status_code=200,
        )
        pi.raw_records.add(it_rec)

    if include_results:
        res_rec = RawRecord.objects.create(
            endpoint=(
                f"/api/pncp/v1/orgaos/{cnpj}/compras/{year}/{purchase_sequence}"
                f"/itens/{item_number}/resultados"
            ),
            params={},
            fetched_at=t_res,
            payload=results_payload
            if results_payload is not None
            else [
                {
                    "numeroItem": item_number,
                    "sequencialResultado": 2,
                    "dataResultado": "2026-10-28",
                    "numeroControlePNCPCompra": control,
                    "valorUnitarioHomologado": 27.8,
                    "situacaoCompraItemResultadoNome": "Informado",
                    "dataCancelamento": None,
                    "niFornecedor": "99999999999",
                    "nomeRazaoSocialFornecedor": "DEMO-Pessoa Física Sigilosa",
                }
            ],
            status_code=200,
        )
        pi.raw_records.add(res_rec)

    return pi


PRICES = ("27.80", "27.90", "28.00")

# Each closed survey gets its own PNCP keys, so several can coexist in one test.
_SURVEY_NUMBERS = itertools.count(1)


def results_payload(cnpj: str, seq: int, price: str, supplier: dict | None = None) -> list[dict]:
    return [
        {
            "numeroItem": 1,
            "sequencialResultado": 2,
            "dataResultado": "2026-10-28",
            "numeroControlePNCPCompra": f"{cnpj}-1-{seq:06d}/2026",
            "valorUnitarioHomologado": float(price),
            "situacaoCompraItemResultadoNome": "Informado",
            "dataCancelamento": None,
            "niFornecedor": "99999999999",
            "nomeRazaoSocialFornecedor": "DEMO-Pessoa Física Sigilosa",
            **(supplier or {}),
        }
    ]


def closed_procurement(
    *,
    prices=PRICES,
    incomplete_candidate: int | None = None,
    demonstration: bool = False,
    disregards: dict[int, str] | None = None,
    estimation_method: str = EstimationMethod.MEAN.value,
    supplier: dict | None = None,
) -> Procurement:
    """Closed synthetic survey: one item, accepted candidates with PNCP records.

    `incomplete_candidate` (1-based) drops that candidate's publication record.
    `supplier` replaces the supplier fields of every result record.
    `disregards` (1-based) maps a candidate to the justification of its manual disregard.
    """
    proc = Procurement.objects.create(title="Processo fictício de emissão", is_demo=demonstration)
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item fictício 1",
        description="Descrição fictícia do item 1",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=estimation_method,
        methodology_justification="Média da série fictícia.",
    )
    survey_number = next(_SURVEY_NUMBERS)
    for index, price in enumerate(prices, start=1):
        cnpj = f"1{survey_number:06d}{index:07d}"
        pi = create_public_item_with_records(
            cnpj=cnpj,
            purchase_sequence=survey_number * 10 + index,
            awarded_price=Decimal(price),
            results_payload=results_payload(cnpj, survey_number * 10 + index, price, supplier),
            include_pub=index != incomplete_candidate,
        )
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
        if disregards and index in disregards:
            ScreeningDecision.disregard(
                item=item, candidate_id=pi.id, justification=disregards[index]
            )
    PriceSurvey.close(proc)
    return proc
