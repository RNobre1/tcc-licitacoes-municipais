import datetime
import hashlib
import json
import re
from decimal import Decimal
from types import SimpleNamespace

from pricing.canonical_form import (
    CANONICAL_FORM_NAME,
    CANONICAL_FORM_VERSION,
    CANONICAL_KEYS,
    PT_METHOD,
    PT_METHOD_SOURCE,
    PT_PRICE_STATUS,
    PT_SCALE_SOURCE,
    PT_SUPPLIER_KIND,
    _serialize_criterion_range,
    build_canonical_document,
    compute_calculation_fingerprint,
    round_centavo,
)
from pricing.estimation import (
    CalculationMemo,
    CalculationMemoEntry,
    CalculationPriceStatus,
    CriterionRange,
    EstimationMethod,
    EstimationMethodSource,
    MadScaleSource,
)
from pricing.provenance import PriceProvenance, Supplier, SupplierKind


def _make_provenance(
    *,
    agency_name: str = "Prefeitura Fictícia A",
    awarded_price: Decimal = Decimal("10.0000"),
    item_number: int = 1,
    result_sequence: int = 1,
    modality_name: str = "Pregão - Eletrônico",
) -> PriceProvenance:
    # Positional args keep RF28 AST guard clean.
    return PriceProvenance(
        agency_name,
        "00000000000000",
        "Secretaria Municipal de Compras",
        "Município Fictício Alfa",
        "PA",
        "00000000000000-1-000001/2026",
        item_number,
        result_sequence,
        datetime.date(2026, 10, 20),
        modality_name,
        datetime.date(2026, 10, 15),
        "DEMO-Papel sulfite A4 75g/m2 caixa",
        "CAIXA",
        Decimal("50.25"),
        awarded_price,
        "https://pncp.gov.br/app/editais/00000000000000/2026/1",
        "https://pncp.gov.br/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens/1/resultados",
        datetime.datetime(2026, 11, 2, 13, 30, tzinfo=datetime.UTC),
        Supplier(SupplierKind.COMPANY, "DEMO-Papelaria Fictícia Ltda", "11222333000181"),
    )


def _assert_keys_ascii_no_accents(obj: object) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert isinstance(k, str)
            assert re.fullmatch(r"[a-z0-9_]+", k), f"Invalid canonical key: {k!r}"
            _assert_keys_ascii_no_accents(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_keys_ascii_no_accents(item)


def _assert_no_floats(obj: object) -> None:
    assert not isinstance(obj, float)
    if isinstance(obj, dict):
        for v in obj.values():
            _assert_no_floats(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_floats(item)


def _collect_all_key_values(cls_or_ns: object) -> list[str]:
    values = []
    for attr, val in vars(cls_or_ns).items():
        if attr.startswith("_"):
            continue
        if isinstance(val, str):
            values.append(val)
    return values


def test_canonical_keys_are_declared_in_one_place_and_accent_free():
    keys = _collect_all_key_values(CANONICAL_KEYS)
    assert len(keys) >= 40
    for key in keys:
        assert re.fullmatch(r"[a-z0-9_]+", key), f"Key not accent-free snake_case: {key!r}"


def test_canonical_document_rounding_all_four_statuses_and_no_floats():
    """Synthetic example with the four statuses together: pure serializer data.

    Real memos never hold DESCARTADO and SINALIZADO at once (the automatic discard needs
    MAD_MIN_AUTO_DISCARD_COUNT prices). This input does not come from the estimator; it only
    checks that the serializer maps each status to its Portuguese name.
    """
    prov_used = _make_provenance(
        agency_name="Prefeitura Fictícia A",
        awarded_price=Decimal("27.8150"),
        item_number=1,
        result_sequence=1,
    )
    prov_discarded = _make_provenance(
        agency_name="Prefeitura Fictícia B",
        awarded_price=Decimal("199.9000"),
        item_number=2,
        result_sequence=2,
    )
    prov_flagged = _make_provenance(
        agency_name="Prefeitura Fictícia C",
        awarded_price=Decimal("41.1234"),
        item_number=3,
        result_sequence=1,
    )
    prov_disregarded = _make_provenance(
        agency_name="Prefeitura Fictícia D",
        awarded_price=Decimal("90.0000"),
        item_number=4,
        result_sequence=3,
    )

    entries = (
        CalculationMemoEntry(
            candidate_id=101,
            agency="Prefeitura Fictícia A",
            date=datetime.date(2026, 10, 15),
            provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
            price=Decimal("27.8150"),
            status=CalculationPriceStatus.USED,
            criterion="MAD sobre o logaritmo do preço",
            threshold=3,
            distance=0.5,
        ),
        CalculationMemoEntry(
            candidate_id=102,
            agency="Prefeitura Fictícia B",
            date=datetime.date(2026, 10, 15),
            provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
            price=Decimal("199.9000"),
            status=CalculationPriceStatus.DISCARDED,
            criterion="MAD sobre o logaritmo do preço",
            threshold=3,
            distance=4.25,
        ),
        CalculationMemoEntry(
            candidate_id=103,
            agency="Prefeitura Fictícia C",
            date=datetime.date(2026, 10, 15),
            provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
            price=Decimal("41.1234"),
            status=CalculationPriceStatus.FLAGGED,
            criterion="MAD sobre o logaritmo do preço",
            threshold=3,
            distance=3.1,
        ),
        CalculationMemoEntry(
            candidate_id=104,
            agency="Prefeitura Fictícia D",
            date=datetime.date(2026, 10, 15),
            provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
            price=Decimal("90.0000"),
            status=CalculationPriceStatus.MANUALLY_DISREGARDED,
            criterion="MAD sobre o logaritmo do preço",
            threshold=3,
            distance=2.1,
            disregard_justification="Especificação incompatível com a necessidade.",
        ),
    )

    memo = CalculationMemo(
        entries=entries,
        initial_count=4,
        remaining_count=2,
        mean=Decimal("27.8150"),
        median=Decimal("27.8150"),
        min=Decimal("27.8150"),
        scale_source=MadScaleSource.MAD,
        scale=0.125,
        criterion_range=CriterionRange(
            lower=18.5,
            upper=42.25,
            display_lower=Decimal("18.50"),
            display_upper=Decimal("42.25"),
            display_places=2,
        ),
        estimation_method=EstimationMethod.MEAN,
        method_source=EstimationMethodSource.ITEM,
        estimated_value=Decimal("27.8150"),
    )

    procurement = SimpleNamespace(
        id=7,
        title="Aquisição de material de expediente — Órgão",
        is_demo=True,
    )
    survey = SimpleNamespace(
        estimation_method="median",
        methodology_justification="Mediana como padrão para mitigar extremos.",
        started_at=datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC),
        closed_at=datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC),
    )
    item = SimpleNamespace(
        id=11,
        short_description="Papel sulfite A4",
        description="Resma de papel sulfite A4 75g/m2, pacote com 500 folhas.",
        quantity=Decimal("3.0000"),
        unit="CAT:UN",
        requesting_department="Secretaria de Educação",
    )
    item_summary = SimpleNamespace(
        estimated_value=Decimal("27.8150"),
        pending=(),
        pending_labels=(),
        calculation_memo=memo,
        effective_method="mean",
        method_source="item",
        method_justification="Série homogênea após descarte.",
        sample_justification="Conjunto validado com duas referências homologadas.",
    )

    provenance_map = {
        (101, Decimal("27.8150")): prov_used,
        (102, Decimal("199.9000")): prov_discarded,
        (103, Decimal("41.1234")): prov_flagged,
        (104, Decimal("90.0000")): prov_disregarded,
    }

    issued_at = datetime.datetime(
        2026,
        12,
        22,
        16,
        0,
        tzinfo=datetime.timezone(datetime.timedelta(hours=-3)),
    )
    doc = build_canonical_document(
        procurement=procurement,
        price_survey=survey,
        items=[item],
        item_summaries={11: item_summary},
        provenance_by_key=provenance_map,
        version=2,
        issued_at=issued_at,
        research_responsible="Maria Fictícia — Pregoeira",
    )
    doc2 = build_canonical_document(
        procurement=procurement,
        price_survey=survey,
        items=[item],
        item_summaries={11: item_summary},
        provenance_by_key=provenance_map,
        version=2,
        issued_at=issued_at,
        research_responsible="Maria Fictícia — Pregoeira",
    )

    # UTF-8 unescaped, compact separators, sorted keys, no floats.
    raw_text = doc.canonical_bytes.decode("utf-8")
    assert "\\u" not in raw_text
    assert "Aquisição de material de expediente — Órgão" in raw_text
    assert hashlib.sha256(doc.canonical_bytes).hexdigest() == doc.canonical_sha256

    parsed = json.loads(raw_text, parse_float=lambda s: (_ for _ in ()).throw(AssertionError(s)))
    assert raw_text == json.dumps(parsed, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    _assert_no_floats(parsed)
    _assert_keys_ascii_no_accents(parsed)

    assert parsed["forma"] == CANONICAL_FORM_NAME == "mapa-de-cotacao"
    assert parsed["versao_forma"] == CANONICAL_FORM_VERSION == 4
    assert parsed["versao"] == 2
    assert re.fullmatch(r"[0-9a-f]{64}", parsed["sal"])
    assert parsed["sal"] != json.loads(doc2.canonical_bytes.decode("utf-8"))["sal"]
    assert parsed["emitido_em"] == "2026-12-22T19:00:00Z"
    assert parsed["pesquisa_iniciada_em"] == "2026-12-22T12:00:00Z"
    assert parsed["pesquisa_encerrada_em"] == "2026-12-22T15:00:00Z"
    assert parsed["processo"]["demonstracao"] is True

    # Rounding: 27.815 -> 27.82; 27.82 * 3 = 83.46; map total = 83.46.
    item_obj = parsed["itens"][0]
    assert item_obj["valor_unitario_estimado"] == "27.82"
    assert item_obj["valor_total"] == "83.46"
    assert parsed["valor_total_mapa"] == "83.46"

    # Full precision preserved on source prices and all 4 statuses included.
    statuses = [p["situacao"] for p in item_obj["precos"]]
    assert statuses == ["usado", "descartado-pelo-criterio", "sinalizado", "desconsiderado"]
    assert item_obj["precos"][0]["procedencia"]["valor_unitario_homologado"] == "27.815"
    assert item_obj["precos"][2]["procedencia"]["valor_unitario_homologado"] == "41.1234"
    assert (
        item_obj["precos"][3]["justificativa_desconsideracao"]
        == "Especificação incompatível com a necessidade."
    )


def _golden_procedencia(agency: str, price_text: str, sequence: int) -> dict:
    return {
        "orgao": agency,
        "cnpj_orgao": "00000000000000",
        "unidade_compradora": "Secretaria Municipal de Compras",
        "municipio": "Município Fictício Alfa",
        "uf": "PA",
        "numero_controle_pncp": "00000000000000-1-000001/2026",
        "numero_item": 1,
        "sequencial_resultado": sequence,
        "data_resultado": "2026-10-20",
        "modalidade": "Pregão - Eletrônico",
        "data_publicacao": "2026-10-15",
        "descricao_origem": "DEMO-Papel sulfite A4 75g/m2 caixa",
        "unidade_origem": "CAIXA",
        "quantidade_origem": "50.25",
        "valor_unitario_homologado": price_text,
        "endereco_portal": "https://pncp.gov.br/app/editais/00000000000000/2026/1",
        "endereco_api_resultado": (
            "https://pncp.gov.br/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens/1/resultados"
        ),
        "consultado_em": "2026-11-02T13:30:00Z",
        "fornecedor": {
            "tipo": "empresa",
            "nome": "DEMO-Papelaria Fictícia Ltda",
            "cnpj": "11222333000181",
        },
    }


def test_canonical_document_golden_fixture_bytes_and_sha256_lock():
    # Frozen example: five prices (used, used, flagged, discarded, manually disregarded with a
    # justification), a criterion range with ties at the sixth place, distances, and every
    # Portuguese value. Renaming a key or value, or changing a decimal place, breaks it.
    # Note: a real memo never holds both a flagged and a discarded price (flagged needs fewer
    # than five prices); this frozen example covers all four statuses on purpose.
    raw = [
        (101, "10.5000", CalculationPriceStatus.USED, 0.0000125, "Prefeitura Modelo A", 1, None),
        (102, "11.0000", CalculationPriceStatus.USED, 0.4, "Prefeitura Modelo B", 2, None),
        (103, "199.9000", CalculationPriceStatus.DISCARDED, 3.5, "Prefeitura Modelo C", 3, None),
        (104, "10.7500", CalculationPriceStatus.FLAGGED, 1.2, "Prefeitura Modelo D", 4, None),
        (
            105,
            "2.5000",
            CalculationPriceStatus.MANUALLY_DISREGARDED,
            2.2,
            "Prefeitura Modelo E",
            5,
            "Preço por caixa em item cotado por unidade.",
        ),
    ]
    entries = tuple(
        CalculationMemoEntry(
            candidate_id=cid,
            agency=agency,
            date=datetime.date(2026, 10, 15),
            provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
            price=Decimal(price),
            status=status,
            criterion="MAD sobre o logaritmo do preço",
            threshold=3,
            distance=distance,
            disregard_justification=justification,
        )
        for cid, price, status, distance, agency, _seq, justification in raw
    )
    memo = CalculationMemo(
        entries=entries,
        initial_count=5,
        remaining_count=3,
        mean=Decimal("10.75"),
        median=Decimal("10.75"),
        min=Decimal("10.5"),
        scale_source=MadScaleSource.MAD,
        scale=0.0745,
        criterion_range=CriterionRange(
            lower=9.1234565,
            upper=12.0000005,
            display_lower=Decimal("9.12"),
            display_upper=Decimal("12.00"),
            display_places=2,
        ),
        estimation_method=EstimationMethod.MEAN,
        method_source=EstimationMethodSource.SURVEY,
        estimated_value=Decimal("10.75"),
    )
    procurement = SimpleNamespace(id=1, title="Compra Fictícia Fixa", is_demo=False)
    survey = SimpleNamespace(
        estimation_method="mean",
        methodology_justification="Média aritmética simples.",
        started_at=datetime.datetime(2026, 11, 1, 10, 0, tzinfo=datetime.UTC),
        closed_at=datetime.datetime(2026, 11, 1, 12, 0, tzinfo=datetime.UTC),
    )
    item = SimpleNamespace(
        id=1,
        short_description="Item Fixo",
        description="Descrição fixa do item.",
        quantity=Decimal("2"),
        unit="CAT:UN",
        requesting_department="Administração",
    )
    item_summary = SimpleNamespace(
        estimated_value=Decimal("10.75"),
        pending=(),
        pending_labels=(),
        calculation_memo=memo,
        effective_method="mean",
        method_source="survey",
        method_justification="",
        sample_justification=(
            "Referências comparáveis: três usadas, uma desconsiderada e uma descartada."
        ),
    )
    provenance_by_key = {
        (cid, Decimal(price)): _make_provenance(
            agency_name=agency,
            awarded_price=Decimal(price),
            item_number=1,
            result_sequence=seq,
        )
        for cid, price, _status, _distance, agency, seq, _j in raw
    }

    doc = build_canonical_document(
        procurement=procurement,
        price_survey=survey,
        items=[item],
        item_summaries={1: item_summary},
        provenance_by_key=provenance_by_key,
        version=1,
        issued_at=datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Servidor Fictício — Chefe de Compras",
        salt="0123456789abcdef" * 4,
    )

    expected_obj = {
        "forma": "mapa-de-cotacao",
        "apresentacao": [
            "quadro-resumo",
            "participacao-no-total",
            "grafico-maiores-itens",
            "especificacao-do-item",
            "fornecedor",
            "descricao-de-origem",
        ],
        "versao_forma": 4,
        "sal": "0123456789abcdef" * 4,
        "versao": 1,
        "emitido_em": "2026-11-01T13:00:00Z",
        "responsavel": "Servidor Fictício — Chefe de Compras",
        "pesquisa_iniciada_em": "2026-11-01T10:00:00Z",
        "pesquisa_encerrada_em": "2026-11-01T12:00:00Z",
        "processo": {"id": 1, "objeto": "Compra Fictícia Fixa", "demonstracao": False},
        "metodologia": {
            "metodo": "media",
            "justificativa": "Média aritmética simples.",
            "fonte": (
                "contratações públicas similares registradas no Portal Nacional de "
                "Contratações Públicas (PNCP), IN SEGES/ME nº 65/2021, art. 5º, II"
            ),
            "criterio_discrepancia": {
                "nome": "MAD sobre o logaritmo do preço",
                "constante_escala": "1.482600",
                "limiar_desvio": "3",
                "tolerancia_distancia": "0.000000001",
                "piso_escala": "0.074381",
                "minimo_descarte_automatico": 5,
                "minimo_triagem_discrepancia": 3,
            },
        },
        "valor_total_mapa": "21.50",
        "itens": [
            {
                "numero": 1,
                "id_item": 1,
                "nome": "Item Fixo",
                "descricao_completa": "Descrição fixa do item.",
                "quantidade": "2",
                "unidade": "UNIDADE",
                "codigo_unidade": "CAT:UN",
                "secretaria": "Administração",
                "metodo_efetivo": "media",
                "origem_metodo": "pesquisa",
                "justificativa_troca_metodo": "",
                "justificativa_conjunto": (
                    "Referências comparáveis: três usadas, uma desconsiderada e uma descartada."
                ),
                "contagem_inicial": 5,
                "contagem_restante": 3,
                "media": "10.75",
                "mediana": "10.75",
                "menor_valor": "10.5",
                "faixa_criterio": {
                    "origem_escala": "desvio-absoluto-mediano",
                    "escala": "0.074500",
                    "inferior": "9.123456",
                    "superior": "12.000000",
                    "inferior_exibicao": "9.12",
                    "superior_exibicao": "12.00",
                },
                "valor_unitario_estimado": "10.75",
                "valor_total": "21.50",
                "precos": [
                    {
                        "id_candidato": 101,
                        "preco_calculo": "10.5",
                        "situacao": "usado",
                        "justificativa_desconsideracao": None,
                        "criterio": "MAD sobre o logaritmo do preço",
                        "limiar": "3",
                        "distancia": "0.000012",
                        "procedencia": _golden_procedencia("Prefeitura Modelo A", "10.5", 1),
                    },
                    {
                        "id_candidato": 102,
                        "preco_calculo": "11",
                        "situacao": "usado",
                        "justificativa_desconsideracao": None,
                        "criterio": "MAD sobre o logaritmo do preço",
                        "limiar": "3",
                        "distancia": "0.400000",
                        "procedencia": _golden_procedencia("Prefeitura Modelo B", "11", 2),
                    },
                    {
                        "id_candidato": 103,
                        "preco_calculo": "199.9",
                        "situacao": "descartado-pelo-criterio",
                        "justificativa_desconsideracao": None,
                        "criterio": "MAD sobre o logaritmo do preço",
                        "limiar": "3",
                        "distancia": "3.500000",
                        "procedencia": _golden_procedencia("Prefeitura Modelo C", "199.9", 3),
                    },
                    {
                        "id_candidato": 104,
                        "preco_calculo": "10.75",
                        "situacao": "sinalizado",
                        "justificativa_desconsideracao": None,
                        "criterio": "MAD sobre o logaritmo do preço",
                        "limiar": "3",
                        "distancia": "1.200000",
                        "procedencia": _golden_procedencia("Prefeitura Modelo D", "10.75", 4),
                    },
                    {
                        "id_candidato": 105,
                        "preco_calculo": "2.5",
                        "situacao": "desconsiderado",
                        "justificativa_desconsideracao": (
                            "Preço por caixa em item cotado por unidade."
                        ),
                        "criterio": "MAD sobre o logaritmo do preço",
                        "limiar": "3",
                        "distancia": "2.200000",
                        "procedencia": _golden_procedencia("Prefeitura Modelo E", "2.5", 5),
                    },
                ],
            }
        ],
    }
    expected_bytes = json.dumps(
        expected_obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")

    assert doc.canonical_bytes == expected_bytes
    assert (
        doc.canonical_sha256 == "ddc3f54e4f12ac6fdd3ad6ae1df96d496d0004d64ca1eb66af7a895486dbdc8b"
    )


def test_portuguese_values_cover_every_enum_member_and_are_accent_free():
    # A new enum member without a Portuguese value must fail here, not reach a document.
    value_maps = (
        (CalculationPriceStatus, PT_PRICE_STATUS),
        (EstimationMethod, PT_METHOD),
        (EstimationMethodSource, PT_METHOD_SOURCE),
        (MadScaleSource, PT_SCALE_SOURCE),
        (SupplierKind, PT_SUPPLIER_KIND),
    )
    for enum_cls, mapping in value_maps:
        assert set(mapping) == set(enum_cls), enum_cls.__name__
        for value in mapping.values():
            assert re.fullmatch(r"[a-z0-9-]+", value), f"Not accent-free: {value!r}"
    assert len({v for _, m in value_maps for v in m.values()}) == sum(len(m) for _, m in value_maps)


def test_money_rounds_to_centavo_half_up_not_half_even():
    # 27.815 is a tie that both rules send to 27.82; 27.825 separates them (half-even gives 27.82).
    assert round_centavo(Decimal("27.815")) == Decimal("27.82")
    assert round_centavo(Decimal("27.825")) == Decimal("27.83")


def _scalar_inputs(*, scale: float, distance: float, lower: float, upper: float) -> dict:
    memo = CalculationMemo(
        entries=(
            CalculationMemoEntry(
                candidate_id=1,
                agency="Prefeitura Modelo",
                date=datetime.date(2026, 10, 15),
                provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
                price=Decimal("10.5000"),
                status=CalculationPriceStatus.USED,
                criterion="MAD sobre o logaritmo do preço",
                threshold=3,
                distance=distance,
            ),
        ),
        initial_count=1,
        remaining_count=1,
        mean=Decimal("10.5"),
        median=Decimal("10.5"),
        min=Decimal("10.5"),
        scale_source=MadScaleSource.MAD,
        scale=scale,
        criterion_range=CriterionRange(
            lower=lower,
            upper=upper,
            display_lower=Decimal("9.12"),
            display_upper=Decimal("12.00"),
            display_places=2,
        ),
        estimation_method=EstimationMethod.MEAN,
        method_source=EstimationMethodSource.SURVEY,
        estimated_value=Decimal("10.5"),
    )
    item_summary = SimpleNamespace(
        estimated_value=Decimal("10.5"),
        pending=(),
        pending_labels=(),
        calculation_memo=memo,
        effective_method="mean",
        method_source="survey",
        method_justification="",
        sample_justification="Apenas uma referência disponível.",
    )
    return {
        "procurement": SimpleNamespace(id=1, title="Compra Fictícia Fixa", is_demo=False),
        "price_survey": SimpleNamespace(
            estimation_method="mean",
            methodology_justification="Média aritmética simples.",
            started_at=datetime.datetime(2026, 11, 1, 10, 0, tzinfo=datetime.UTC),
            closed_at=datetime.datetime(2026, 11, 1, 12, 0, tzinfo=datetime.UTC),
        ),
        "items": [
            SimpleNamespace(
                id=1,
                short_description="Item Fixo",
                description="Descrição fixa do item.",
                quantity=Decimal("2"),
                unit="CAT:UN",
                requesting_department="Administração",
            )
        ],
        "item_summaries": {1: item_summary},
    }


def test_scalars_are_fixed_at_six_places_half_even_and_money_keeps_its_rule():
    # Ties at the sixth place: 0.0000125 -> 0.000012 and 9.1234565 -> 9.123456 (half-even).
    inputs = _scalar_inputs(scale=0.0745, distance=0.0000125, lower=9.1234565, upper=12.0000005)
    doc = build_canonical_document(
        **inputs,
        provenance_by_key={
            (1, Decimal("10.5000")): _make_provenance(awarded_price=Decimal("10.5000"))
        },
        version=1,
        issued_at=datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Servidor Fictício — Chefe de Compras",
        salt="0123456789abcdef" * 4,
    )
    parsed = json.loads(doc.canonical_text)
    criterio = parsed["metodologia"]["criterio_discrepancia"]
    item = parsed["itens"][0]
    faixa = item["faixa_criterio"]

    assert faixa["escala"] == "0.074500"
    assert faixa["inferior"] == "9.123456"
    assert faixa["superior"] == "12.000000"
    assert item["precos"][0]["distancia"] == "0.000012"
    assert criterio["constante_escala"] == "1.482600"
    assert criterio["piso_escala"] == "0.074381"
    # Money keeps the centavo rule and the exact decimal of the price.
    assert faixa["inferior_exibicao"] == "9.12"
    assert item["precos"][0]["preco_calculo"] == "10.5"
    assert item["valor_unitario_estimado"] == "10.50"


def test_calculation_fingerprint_uses_the_same_six_place_text_as_the_form():
    base = compute_calculation_fingerprint(
        **_scalar_inputs(scale=0.07450001, distance=0.2, lower=9.1, upper=12.0)
    )
    same_at_seventh_place = compute_calculation_fingerprint(
        **_scalar_inputs(scale=0.07450004, distance=0.2, lower=9.1, upper=12.0)
    )
    moved_at_sixth_place = compute_calculation_fingerprint(
        **_scalar_inputs(scale=0.074501, distance=0.2, lower=9.1, upper=12.0)
    )

    assert base == same_at_seventh_place
    assert base != moved_at_sixth_place


def test_threshold_values_are_decimal_text_because_integers_are_only_for_counts_and_sequences():
    # Part B.1: integer only for counts and sequence numbers. A discrepancy threshold is neither.
    prov = _make_provenance(awarded_price=Decimal("10.5000"))
    entry = CalculationMemoEntry(
        candidate_id=1,
        agency="Prefeitura Modelo",
        date=datetime.date(2026, 10, 15),
        provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
        price=Decimal("10.5000"),
        status=CalculationPriceStatus.USED,
        criterion="MAD sobre o logaritmo do preço",
        threshold=3,
        distance=0.5,
    )
    memo = CalculationMemo(
        entries=(entry,),
        initial_count=1,
        remaining_count=1,
        mean=Decimal("10.5"),
        median=Decimal("10.5"),
        min=Decimal("10.5"),
        scale_source=MadScaleSource.FLOOR,
        scale=0.0745,
        criterion_range=CriterionRange(
            lower=9.0,
            upper=12.0,
            display_lower=Decimal("9.00"),
            display_upper=Decimal("12.00"),
            display_places=2,
        ),
        estimation_method=EstimationMethod.MEAN,
        method_source=EstimationMethodSource.SURVEY,
        estimated_value=Decimal("10.5"),
    )
    procurement = SimpleNamespace(id=1, title="Compra Fictícia Fixa", is_demo=False)
    survey = SimpleNamespace(
        estimation_method="mean",
        methodology_justification="Média aritmética simples.",
        started_at=datetime.datetime(2026, 11, 1, 10, 0, tzinfo=datetime.UTC),
        closed_at=datetime.datetime(2026, 11, 1, 12, 0, tzinfo=datetime.UTC),
    )
    item = SimpleNamespace(
        id=1,
        short_description="Item Fixo",
        description="Descrição fixa do item.",
        quantity=Decimal("2"),
        unit="CAT:UN",
        requesting_department="Administração",
    )
    item_summary = SimpleNamespace(
        estimated_value=Decimal("10.5"),
        pending=(),
        pending_labels=(),
        calculation_memo=memo,
        effective_method="mean",
        method_source="survey",
        method_justification="",
        sample_justification="Apenas uma referência disponível.",
    )

    doc = build_canonical_document(
        procurement=procurement,
        price_survey=survey,
        items=[item],
        item_summaries={1: item_summary},
        provenance_by_key={(1, Decimal("10.5000")): prov},
        version=1,
        issued_at=datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Servidor Fictício — Chefe de Compras",
        salt="0123456789abcdef" * 4,
    )
    parsed = json.loads(doc.canonical_text)

    criterio = parsed["metodologia"]["criterio_discrepancia"]
    assert criterio["limiar_desvio"] == "3"
    assert parsed["itens"][0]["precos"][0]["limiar"] == "3"


def test_calculation_fingerprint_ignores_version_salt_issued_at_responsible_and_provenance():
    prov_a = _make_provenance(agency_name="Órgão A", awarded_price=Decimal("10.00"))
    prov_b = _make_provenance(agency_name="Órgão B Diferente", awarded_price=Decimal("10.00"))
    memo = CalculationMemo(
        entries=(
            CalculationMemoEntry(
                candidate_id=1,
                agency="Órgão A",
                date=datetime.date(2026, 10, 15),
                provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
                price=Decimal("10.00"),
                status=CalculationPriceStatus.USED,
            ),
        ),
        initial_count=1,
        remaining_count=1,
        mean=Decimal("10"),
        median=Decimal("10"),
        min=Decimal("10"),
        estimation_method=EstimationMethod.MEAN,
        method_source=EstimationMethodSource.SURVEY,
        estimated_value=Decimal("10"),
    )
    procurement = SimpleNamespace(id=5, title="Compra X", is_demo=False)
    survey = SimpleNamespace(
        estimation_method="mean",
        methodology_justification="Justificativa",
        started_at=datetime.datetime(2026, 11, 1, 10, 0, tzinfo=datetime.UTC),
        closed_at=datetime.datetime(2026, 11, 1, 12, 0, tzinfo=datetime.UTC),
    )
    item = SimpleNamespace(
        id=9,
        short_description="Item",
        description="Descrição completa.",
        quantity=Decimal("5"),
        unit="CAT:UN",
        requesting_department="Saúde",
    )
    item_summary = SimpleNamespace(
        estimated_value=Decimal("10"),
        pending=(),
        pending_labels=(),
        calculation_memo=memo,
        effective_method="mean",
        method_source="survey",
        method_justification="",
        sample_justification="Justificativa do conjunto.",
    )

    doc_v1 = build_canonical_document(
        procurement=procurement,
        price_survey=survey,
        items=[item],
        item_summaries={9: item_summary},
        provenance_by_key={(1, Decimal("10.00")): prov_a},
        version=1,
        issued_at=datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Pessoa 1",
    )
    doc_v2 = build_canonical_document(
        procurement=procurement,
        price_survey=survey,
        items=[item],
        item_summaries={9: item_summary},
        provenance_by_key={(1, Decimal("10.00")): prov_b},
        version=2,
        issued_at=datetime.datetime(2026, 11, 2, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Pessoa 2",
    )
    fp_summary = compute_calculation_fingerprint(
        procurement=procurement,
        price_survey=survey,
        items=[item],
        item_summaries={9: item_summary},
    )

    assert doc_v1.calculation_fingerprint == doc_v2.calculation_fingerprint == fp_summary

    # Changing calculation inputs (e.g. quantity or justification) changes fingerprint.
    changed_item = SimpleNamespace(**{**vars(item), "quantity": Decimal("6")})
    fp_changed = compute_calculation_fingerprint(
        procurement=procurement,
        price_survey=survey,
        items=[changed_item],
        item_summaries={9: item_summary},
    )
    assert fp_changed != fp_summary


def test_criterion_display_bounds_keep_two_places_when_they_end_in_zero():
    # The display limits are printed to the centavo. A bound ending in zero keeps its two places:
    # "18.50", not "18.5". (Six-place text or the simple decimal rule would print "18.5".)
    from types import SimpleNamespace

    from pricing.canonical_form import CANONICAL_KEYS as k

    memo = SimpleNamespace(
        criterion_range=SimpleNamespace(
            lower=Decimal("9.1234565"),
            upper=Decimal("12.0000005"),
            display_lower=Decimal("18.50"),
            display_upper=Decimal("42.00"),
            display_places=2,
        ),
        scale=Decimal("0.0745"),
        scale_source=None,
    )

    serialized = _serialize_criterion_range(memo)

    assert serialized[k.INFERIOR_EXIBICAO] == "18.50"
    assert serialized[k.SUPERIOR_EXIBICAO] == "42.00"


def test_criterion_display_bounds_keep_the_decimal_places_of_their_item():
    # A four-decimal item keeps the band on its grid: "0.0120", not the centavo "0.01".
    from types import SimpleNamespace

    from pricing.canonical_form import CANONICAL_KEYS as k

    memo = SimpleNamespace(
        criterion_range=SimpleNamespace(
            lower=Decimal("0.012"),
            upper=Decimal("0.01875"),
            display_lower=Decimal("0.0120"),
            display_upper=Decimal("0.0187"),
            display_places=4,
        ),
        scale=Decimal("0.0745"),
        scale_source=None,
    )

    serialized = _serialize_criterion_range(memo)

    assert serialized[k.INFERIOR_EXIBICAO] == "0.0120"
    assert serialized[k.SUPERIOR_EXIBICAO] == "0.0187"
