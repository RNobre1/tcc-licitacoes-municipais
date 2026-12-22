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
from pricing.provenance import PriceProvenance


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
    assert parsed["versao_forma"] == CANONICAL_FORM_VERSION == 1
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
    assert statuses == ["used", "discarded", "flagged", "manually_disregarded"]
    assert item_obj["precos"][0]["procedencia"]["valor_unitario_homologado"] == "27.815"
    assert item_obj["precos"][2]["procedencia"]["valor_unitario_homologado"] == "41.1234"
    assert (
        item_obj["precos"][3]["justificativa_desconsideracao"]
        == "Especificação incompatível com a necessidade."
    )


def test_canonical_document_golden_fixture_bytes_and_sha256_lock():
    prov = _make_provenance(
        agency_name="Prefeitura Modelo",
        awarded_price=Decimal("10.5000"),
        item_number=1,
        result_sequence=1,
        modality_name="Pregão - Eletrônico",
    )
    memo = CalculationMemo(
        entries=(
            CalculationMemoEntry(
                candidate_id=1,
                agency="Prefeitura Modelo",
                date=datetime.date(2026, 10, 15),
                provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
                price=Decimal("10.5000"),
                status=CalculationPriceStatus.USED,
            ),
        ),
        initial_count=1,
        remaining_count=1,
        mean=Decimal("10.5"),
        median=Decimal("10.5"),
        min=Decimal("10.5"),
        scale_source=None,
        scale=None,
        criterion_range=None,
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
        provenance_by_key={(1, Decimal("10.5")): prov},
        version=1,
        issued_at=datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Servidor Fictício — Chefe de Compras",
        salt="0123456789abcdef" * 4,
    )

    expected_obj = {
        "forma": "mapa-de-cotacao",
        "versao_forma": 1,
        "sal": "0123456789abcdef" * 4,
        "versao": 1,
        "emitido_em": "2026-11-01T13:00:00Z",
        "pesquisa_iniciada_em": "2026-11-01T10:00:00Z",
        "pesquisa_encerrada_em": "2026-11-01T12:00:00Z",
        "processo": {"id": 1, "objeto": "Compra Fictícia Fixa", "demonstracao": False},
        "responsavel": "Servidor Fictício — Chefe de Compras",
        "metodologia": {
            "metodo": "mean",
            "justificativa": "Média aritmética simples.",
            "fonte": (
                "contratações públicas similares registradas no Portal Nacional de "
                "Contratações Públicas (PNCP), IN SEGES/ME nº 65/2021, art. 5º, II"
            ),
            "criterio_discrepancia": {
                "nome": "MAD sobre o logaritmo do preço",
                "constante_escala": "1.4826",
                "limiar_desvio": "3",
                "tolerancia_distancia": "0.000000001",
                "piso_escala": "0.07438118377140325",
                "minimo_descarte_automatico": 5,
                "minimo_triagem_discrepancia": 3,
            },
        },
        "valor_total_mapa": "21.00",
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
                "metodo_efetivo": "mean",
                "origem_metodo": "survey",
                "justificativa_troca_metodo": "",
                "justificativa_conjunto": "Apenas uma referência disponível.",
                "contagem_inicial": 1,
                "contagem_restante": 1,
                "media": "10.5",
                "mediana": "10.5",
                "menor_valor": "10.5",
                "faixa_criterio": None,
                "valor_unitario_estimado": "10.50",
                "valor_total": "21.00",
                "precos": [
                    {
                        "id_candidato": 1,
                        "preco_calculo": "10.5",
                        "situacao": "used",
                        "justificativa_desconsideracao": None,
                        "criterio": None,
                        "limiar": None,
                        "distancia": None,
                        "procedencia": {
                            "orgao": "Prefeitura Modelo",
                            "cnpj_orgao": "00000000000000",
                            "unidade_compradora": "Secretaria Municipal de Compras",
                            "municipio": "Município Fictício Alfa",
                            "uf": "PA",
                            "numero_controle_pncp": "00000000000000-1-000001/2026",
                            "numero_item": 1,
                            "sequencial_resultado": 1,
                            "data_resultado": "2026-10-20",
                            "modalidade": "Pregão - Eletrônico",
                            "data_publicacao": "2026-10-15",
                            "descricao_origem": "DEMO-Papel sulfite A4 75g/m2 caixa",
                            "unidade_origem": "CAIXA",
                            "quantidade_origem": "50.25",
                            "valor_unitario_homologado": "10.5",
                            "endereco_portal": (
                                "https://pncp.gov.br/app/editais/00000000000000/2026/1"
                            ),
                            "endereco_api_resultado": (
                                "https://pncp.gov.br/api/pncp/v1/orgaos/00000000000000"
                                "/compras/2026/1/itens/1/resultados"
                            ),
                            "consultado_em": "2026-11-02T13:30:00Z",
                        },
                    }
                ],
            }
        ],
    }
    expected_bytes = json.dumps(
        expected_obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")

    assert doc.canonical_bytes == expected_bytes
    assert doc.canonical_sha256 == (
        "e558feece4037e1e4bafa1c19428920e87793f6d140e3ad4deb92d811d9ccad9"
    )


def test_money_rounds_to_centavo_half_up_not_half_even():
    # 27.815 is a tie that both rules send to 27.82; 27.825 separates them (half-even gives 27.82).
    assert round_centavo(Decimal("27.815")) == Decimal("27.82")
    assert round_centavo(Decimal("27.825")) == Decimal("27.83")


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
