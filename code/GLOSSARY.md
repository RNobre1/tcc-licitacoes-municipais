# Domain glossary

The code is written in English. The domain is not. Brazilian public procurement
law, the people who use this system and the thesis that describes it all speak
Portuguese, and many of their terms have no exact English equivalent.

This file is the **single source** for how each domain term becomes an
identifier. Without it, every module translates on its own, and the code slowly
stops matching the law, the requirements and the thesis text.

**The rule:** a new domain term is added here **first**, and only then used in
code. If you are about to name something after a domain concept and it is not
in this table, stop and add it.

What the user sees on screen stays in Portuguese. This table is about names in
the code, not about interface text.

## Naming conventions

- Classes and Django models: `PascalCase`, singular — `RequestedItem`, not `RequestedItems`.
- Functions, variables, modules and packages: `snake_case`.
- Acronyms from the domain (ETP, TR, PNCP) are spelled out in class names and kept lowercase only when they are proper nouns — `pncp` is the name of a portal, so it stays.

## Terms

### The procurement and who takes part in it

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| processo de contratação | `Procurement` | One procurement case, from the first demand to the signed documents |
| objeto do processo | `title` | Required object/title of a `Procurement` |
| registro de demonstração | `is_demo` | Boolean flag marking `Procurement` rows loaded from `demo_data`, keeping invented prototype rows distinct from registered procurements |
| secretaria demandante | `RequestingDepartment` | The municipal department that asks for the purchase (stored as optional `requesting_department` on `RequestedItem`) |
| setor de licitações | `ProcurementOffice` | The office that runs the procurement. Its staff are the users of this system |
| documento de formalização de demanda | `DemandRequest` | The document in which a department formalizes a need |
| item demandado | `RequestedItem` | Something a department asks for: optional `short_description`, required `description`, positive `quantity`, canonical `unit`, and optional `requesting_department` |
| importação por planilha | `item_import` | Bringing the requested items of a process from an .xlsx or .csv file; each line read is a `SpreadsheetRow`, checked on the screen before it is saved |
| descrição completa | `description` | Full item specification on a `RequestedItem` (or `PublicItem`), combined with `short_description` to form `query_text` |
| quantidade | `quantity` | Positive decimal quantity requested for a `RequestedItem` (or published on a `PublicItem`) |
| unidade de fornecimento | `unit` | The unit in which an item is supplied — stored on `RequestedItem` as a `canonical_unit_key` from `unit_manifest`, and on `PublicItem` as a free-text `unit_spelling` |
| órgão | `agency` | A public body that published a contract or a price |

### Supply units

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| catálogo de unidades | `unit_catalog` | Official supply-unit catalog from Compras.gov.br (`CATMAT`/`CATSER`), the source of canonical unit keys |
| instantâneo do catálogo | `catalog_snapshot` | Versioned JSON snapshot of the official `unit_catalog` with retrieval date, source URLs, and SHA-256 payload digest |
| manifesto de unidades | `unit_manifest` | Single module declaring canonical unit keys and hand-added spellings with reasons |
| grafia de unidade | `unit_spelling` | Free-text string representing a supply unit as written in PNCP or a quotation report |
| chave canônica de unidade | `canonical_unit_key` | Closed canonical identifier derived from the `unit_catalog` (or a `project_unit_key`), also stored in `RequestedItem.unit` |
| chave de unidade do projeto | `project_unit_key` | Closed canonical key declared in `unit_manifest` outside `unit_catalog` (`PROJ:SERVICO`, `PROJ:KIT`, `PROJ:DIARIA`), kept distinct from catalog keys pending domain-expert review |
| grafia curta ambígua | `ambiguous_short_form` | A short `unit_spelling` with two or more plausible readings among comparable units, such as `lt` for litro or lata. Declared once in `AMBIGUOUS_SHORT_FORMS` with its reason, and blocked on every lookup path, so it always lands in `unrecognized_unit` |
| classe não reconhecida | `unrecognized_unit` | Explicit fallback class for any `unit_spelling` that maps to no `canonical_unit_key` |
| embalagem | `packaging` | Packaging treated as its own supply unit (box, bottle, packet); never converted to its content |
| conteúdo da embalagem | `packaging_content` | Quantity or measure metadata extracted from a `unit_spelling` (e.g., `100 UN` in `CAIXA 100 UN`); stored as an attribute and excluded from comparison |
| par de medida pura | `pure_measure_pair` | Pair of different canonical non-packaging units with an exact arithmetic conversion factor (`g`/`kg`, `ml`/`l`, `dozen`/`unit`) |
| equivalência de unidades | `units_equal` | Closed-vocabulary equality check: true iff both spellings resolve to the same `canonical_unit_key` or match under `normalize_unit` |

### Consolidating demands

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| consolidação de demandas | `consolidation` | Merging the same item requested by more than one department |
| descrição de consenso | `consensus_description` | The single description agreed for a consolidated item |
| quantidade de cada secretaria | `DepartmentQuantity` | How much of a consolidated item one department asked for; the item has the sum |

### Documents

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| estudo técnico preliminar (ETP) | `PreliminaryTechnicalStudy` | The study that analyses the need and sizes the solution |
| termo de referência (TR) | `TermsOfReference` | The document that sets the rules of the contract |
| minuta | `draft` | The first, unsigned version of a document |

### Price survey

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| pesquisa de preços | `PriceSurvey` | Per-procurement price survey record storing the chosen statistical `estimation_method` (blank until chosen), free-text `methodology_justification`, `started_at`, and `closed_at` (`created_at`, `updated_at`) |
| início da pesquisa | `started_at` | UTC timestamp recorded on `PriceSurvey` when item screening is first opened for the procurement; immutable once set |
| encerramento da pesquisa | `closed_at` | UTC timestamp recorded on `PriceSurvey` when the operator closes the survey; moves to the change timestamp on post-closing price or effective-method changes |
| fuso horário do órgão | `ORGANIZATION_TIMEZONE` | IANA timezone (`America/Santarem`, labeled `ORGANIZATION_TIMEZONE_LABEL`) used to display survey instants without altering stored UTC timestamps or `PNCP_TIMEZONE` |
| rótulo do fuso horário do órgão | `ORGANIZATION_TIMEZONE_LABEL` | Portuguese timezone label (`"hora legal do Pará"`) paired with `ORGANIZATION_TIMEZONE` when formatting survey instants |
| formatar instante da pesquisa | `format_survey_instant` | Helper that converts a UTC survey timestamp to `ORGANIZATION_TIMEZONE` with its dynamic `UTC` offset and Portuguese wording |
| data da conclusão do resultado | `result_date` | Award/result date (`dataResultado`) extracted from the valid `/resultados` `RawRecord` chosen by `select_valid_result`, or `None` when absent or earlier than `PROCUREMENT_LAW_EFFECTIVE_ON` |
| âncora da validade do preço | `PriceAgeAnchor` | Enum selecting which survey date anchors the one-year contract age check (`closing_or_today` vs `started_at`), configured in one place via `DEFAULT_PRICE_AGE_ANCHOR` |
| data-limite de um ano | `one_year_cutoff_date` | Pure helper returning the same day and month of the prior year for a reference date (mapping Feb 29 to Mar 1) |
| contratação concluída há mais de um ano | `is_older_than_one_year` | Pure predicate returning `True` when `result_date` is strictly before `one_year_cutoff_date` in `ORGANIZATION_TIMEZONE` (C46) |
| avisos de contratação antiga | `old_contract_warnings` | Per-item non-blocking warning lines on `procurement_detail` naming each price in calculation (`remaining_entries`, agency and value) from contracts concluded more than one year ago |
| pode encerrar pesquisa | `can_close_price_survey` | Single predicate checking that a `PriceSurvey` is started, has at least one item, and has zero survey or item pending requirements |
| preço elegível para cálculo | `eligible_calculation_price` | Pure helper returning a candidate's usable awarded price when its unit matches the requested item's unit, or `None` |
| preço que entra no cálculo | `candidate_calculation_price` | Single pure predicate returning the price a candidate brings to an item's calculation (accepted, not `manually_disregarded`, matching unit or confirmed as the same package, usable awarded price), or `None` |
| registrar preço homologado do candidato | `record_candidate_awarded_price` | Model-layer method persisting an on-demand `awarded_unit_price` update and advancing `closed_at` on affected closed surveys when a candidate's calculation price changes |
| estimação do item | `ItemEstimation` | Per-item estimation record (`item` nullable `SET_NULL` + snapshot copies): optional item-level `estimation_method` override, `method_justification`, `sample_justification`, `created_at`, and `updated_at` |
| método do valor estimado | `EstimationMethod` | Closed vocabulary of statistical estimation methods: `mean`, `median` and `min`, named in IN 65/2021, art. 6, and `sanitized_mean`, the mean after its own criterion takes discrepant prices out (RN09) |
| origem do método | `EstimationMethodSource` | Origin of an item's effective `estimation_method` (`survey` for the procurement's `PriceSurvey`, `item` for an item-level override), stored as `method_source` |
| município da compra | `PurchaseMunicipality` | IBGE code of the municipality of the buying unit of a purchase, kept only for purchases of the home state |
| localidade | `Place` | One choice of the place filter: a region of Brazil, a state, or a part of Pará, in `ingestion/places.py`. The parts of Pará are the intermediate geographic regions of IBGE; `pa-oeste` joins Santarém and Altamira |
| filtros da busca | `ScreeningFilters` | What the operator turned on in the screening: awarded only, price range (`price_min`, `price_max`), place, unit filter (`unit`) and quantity range (`qty_min`, `qty_max`). All off when the page opens |
| filtro de unidade | `unit` | Screening filter on the supply unit of each candidate, compared by canonical unit (`pricing_units_match`). `item` means the unit of the item at the time of the search; a key of `UNIT_MANIFEST` means that unit. Empty means any unit |
| faixa de quantidade | `quantity_range` (`qty_min`, `qty_max`) | Screening filter on the quantity of the purchase shown in the row, in the unit of that purchase, both ends included, one alone enough. A candidate without quantity is outside any range |
| filtros mantidos do item anterior | `carried` | The awarded-only filter and the place that a first opening of an item takes from the user's latest presentation of another item of the same procurement. Nothing else carries: words, expected price, price range, unit and quantity belong to the item. Shown as a notice below the search, with the link to start over |
| preço candidato | `PriceCandidate` | A price found in public records that may be comparable to the requested item |
| triagem | `screening` | The operator deciding, candidate by candidate, whether it is comparable |
| decisão da triagem | `ScreeningDecision` | Database record of the operator's current decision (`accept` or `reject`, from `Decision`) and optional manual disregard (`manually_disregarded`, `disregard_justification`) for a candidate on a `RequestedItem`: nullable `item` (`SET_NULL`), snapshot copies (`recorded_item_id`, `item_short_description`, `item_description`), `candidate_id`, `decision`, creation timestamp, and last-changed timestamp (`updated_at`) |
| aceitos fora desta lista | `out_of_list_candidates` | Accepted `Candidate` items for a `RequestedItem` that do not appear in the current screening list (another query, another page or the awarded-only filter), displayed for inspection and decision |
| página da triagem | `page` | One slice of 20 candidates, from 1 to `MAX_SCREENING_PAGES`. The first is the search of 20 as evaluated; the others come from one wider search without what the first already showed |
| somente preços homologados | `awarded_only` | Screening filter, off by default, that keeps only candidates with an `awarded_unit_price`, scanning up to `AWARDED_FILTER_SCAN_CAP` of them |
| consulta da triagem | `ScreeningQuery` | Database record of each executed screening search for a `RequestedItem`: nullable `item` (`SET_NULL`), snapshot copies (`recorded_item_id`, `item_short_description`, `item_description`), `query_text`, `is_item_text`, and creation timestamp (never `expected_price`) |
| apresentação da triagem | `ScreeningPresentation` | Append-only record of one list the screening page showed: the question (`query_text`, `is_item_text`, `expected_price_given`, `expected_price`, date window), the corpus state, the outcome and PNCP failure count, whether the filter was on (`awarded_only`), the item's unit, the unit filter and the quantity range (`unit_filter`, `qty_min`, `qty_max`), the viewer (`presented_to`, `presented_at`), and `candidates` as JSON in shown order, each with its `proximity` as the screen printed it. Written when the list differs from the last one the same user saw for the item; never written by `warm_screenings` |
| evento de decisão da triagem | `ScreeningDecisionEvent` | Append-only record of one change of a candidate's decision: `action` (`accept`, `reject`, `disregard`, `restore`), `candidate_id`, `decided_by`, `decided_at`, `justification`, and the latest `ScreeningPresentation` of that item and user that listed the candidate (nullable). Written in the same transaction as the `ScreeningDecision` change |
| ação da decisão | `action` | The operator's step on a candidate, one of `accept`, `reject`, `disregard`, `restore`. Repeating an action that changes nothing writes no `ScreeningDecisionEvent` |
| unidade equivalente | `equivalent_to_unit` | The unit of the item when the operator confirmed that an accepted price, in another unit, is the same package. It counts only while the item keeps that unit; a change of the item's unit takes the price out again and the screen asks again |
| justificativa da unidade equivalente | `unit_equivalence_justification` | Free-text reason the operator gives when confirming the same package (prefilled with "A descrição do item no PNCP traz a mesma embalagem pedida."). Required, and kept with the confirmation in the quotation map |
| confirmar unidade equivalente | `confirm_unit` | Action of `ScreeningDecisionEvent`: the operator confirms that an accepted price in another unit is the same package, with its justification in the event. Refused for an unaccepted price, for a price whose unit already matches, and for a price with no awarded price |
| desfazer a equivalência | `withdraw_unit` | Action of `ScreeningDecisionEvent`: the confirmation is taken back and the price leaves the calculation again |
| faixa de comparabilidade | `comparability_band` | Band of a candidate by `similarity`: `high` from `BAND_HIGH_MIN`, `medium` from `BAND_MEDIUM_MIN`, `low` below. Stored on each presentation entry as shown, because the thresholds are provisional |
| linha dos menos parecidos | `low_band_candidate_id` | The divider row, before the first candidate of the `low` comparability band on each page, with the line "Daqui para baixo, menos parecidos com o pedido. Confira a descrição.". Drawn only where the band is low; it does not move when a price is accepted or discarded |
| aquecimento da triagem | `warm_screenings` | Management command that runs the screen's own search for each item of the given procurements and stores the awarded prices of their pending candidates before the operator opens the screen. It records no survey start, no `ScreeningQuery` and no decision, so a PNCP outage on the day of the session does not delay the screen |
| identificador registrado do item | `recorded_item_id` | Snapshot copy of `RequestedItem.id` stored on `ScreeningQuery`, `ScreeningDecision`, and `ItemEstimation` at record time so records remain grouped if the item is deleted |
| nome registrado do item | `item_short_description` | Snapshot copy of `RequestedItem.short_description` stored on `ScreeningQuery`, `ScreeningDecision`, and `ItemEstimation` at record time |
| descrição registrada do item | `item_description` | Snapshot copy of `RequestedItem.description` stored on `ScreeningQuery`, `ScreeningDecision`, and `ItemEstimation` at record time |
| texto do item (na consulta) | `is_item_text` | Boolean flag on `ScreeningQuery` marking whether `query_text` matches the composed item text rather than a rewritten operator query |
| semelhança do item | `similarity` | First ranking dimension: how close the candidate's description is to the requested item |
| proximidade de valor | `price_proximity` | Second ranking dimension: how close the candidate's price is to the expected price |
| preço esperado | `expected_price` | The operator's own estimate, optional |
| preço esperado informado | `expected_price_given` | Boolean on `ScreeningPresentation` saying whether the operator gave an expected price. True exactly when `expected_price` is set, except in rows written before migration 0011, which have the flag and no number |
| preço esperado gravado | `ScreeningPresentation.expected_price` | Exact decimal the operator typed, as text in canonical form (no trailing zeros); null when none was given. Stored only in that table, never in any other table, session or log: it can be a sealed budget |
| ordenação | `ranking` | Ordering candidates by the two dimensions above, **never merged into one score** |
| valor estimado | `estimated_value` | Exact `Decimal` value the price survey produces for an item under its effective `estimation_method` when at least one price remains |
| regra de arredondamento do valor estimado | `ESTIMATE_ROUNDING` | Single rounding rule constant in `pricing/money.py` (`ROUND_HALF_UP`, to the nearest centavo, as the commercial price database does; decision D14) applied wherever `estimated_value` (or screening panel `mean`, `median`, `min`) is closed to centavos |
| fechar valor em centavos | `round_centavo` | Single function in `pricing/money.py` rounding a `Decimal` value to two decimal places under `ESTIMATE_ROUNDING` |
| formatar valor estimado | `format_estimated_money` | Formatter (and `estimated_money` template filter) rounding a value via `round_centavo` and formatting it with Brazilian separators |
| valor estimado abaixo de um centavo | `is_estimate_below_centavo` | Predicate returning `True` when exact `estimated_value > 0` rounds to zero centavos under `ESTIMATE_ROUNDING` (RN05) |
| critério de cálculo | `estimation_method` | The statistical criterion used to reach the estimated value, among those the regulation allows |
| média | `mean` | The arithmetic mean of the prices. One of the three methods of art. 6 of IN 65/2021 |
| mediana | `median` | The middle price; with an even count, the mean of the two middle prices. One of the three methods of art. 6 |
| menor valor | `min` | The lowest of the prices. One of the three methods of art. 6 |
| média saneada | `sanitized_mean` | The mean after the sanitization, the method of the commercial price database: while the sample coefficient of variation is above 25%, the price farthest from the mean leaves if it is beyond one standard deviation. Rebuilt in `docs/pesquisas/media-saneada-no-banco-de-precos.md` |
| saneamento | `sanitization` | The steps of the sanitized mean, each a `SanitizationStep` with how many prices were in, their mean, `deviation`, `variation` and the removed price |
| desvio-padrão | `deviation` | Sample standard deviation of the prices of a step, divided by n − 1 |
| coeficiente de variação | `variation` | Standard deviation divided by the mean, shown as a percentage |
| justificativa | `justification` | The written reason the process needs when the estimated value rests on fewer than three prices (RN06, IN 65/2021, art. 6, § 5) |
| justificativa da metodologia | `methodology_justification` | Free-text justification written by the operator on `PriceSurvey` explaining the statistical methodology adopted for the procurement (IN 65/2021, art. 3, VI) |
| justificativa da troca de método | `method_justification` | Free-text justification written by the operator on `ItemEstimation` when an item overrides the procurement's `PriceSurvey` estimation method |
| justificativa do conjunto | `sample_justification` | Free-text justification written by the operator on `ItemEstimation` when fewer than three prices remain in the item's calculation (IN 65/2021, art. 6, § 5; RN06) |
| o que entra no mapa | `MapOption` | One part of the quotation map that the person may leave out or ask for, in `pricing/map_options.py`. What the regulation asks for is not an option and is always there |
| participação no total | `share` | Total of an item as a percentage of the total of the map |
| órgão que responde pela pesquisa | `ORGANIZATION_NAME` | Name, CNPJ and department at the top of the quotation map, from the environment |
| memória de cálculo | `calculation_memo` | The record of how the estimated value was reached (`CalculationMemo` and `CalculationMemoEntry`), including `estimation_method`, `method_source`, and exact `estimated_value` |
| preço discrepante | `outlier` | An accepted usable price whose log-distance from the median exceeds `threshold + distance_tolerance` |
| desvio absoluto mediano (MAD) | `mad` | Median absolute deviation scaled by `1.4826` (`1.4826 * median(\|x - median(x)\|)`) over `x = ln(price)`, following Leys et al. (2013) |
| limiar | `threshold` | Cutoff distance in scale units above which an accepted price is treated as an outlier (`3`) |
| tolerância de distância | `distance_tolerance` | Float-comparison tolerance (`MAD_DISTANCE_TOLERANCE = 1e-9`) added to `threshold` so exact boundary ratios (80%–125% of median) are never discarded or flagged |
| piso do MAD | `mad_floor` | Minimum dispersion scale `ln(1.25) / 3` (`MAD_FLOOR`, ~0.0744) applied via `max(mad, MAD_FLOOR)` so prices within 80%–125% of the median are never discarded or flagged |
| origem da escala | `scale_source` | Per-item record in `CalculationMemo` showing whether the distance denominator used `mad` or `floor` (`MadScaleSource`) |
| faixa do critério | `criterion_range` | Acceptable price interval `[median * exp(-3 * scale), median * exp(3 * scale)]` computed when `n >= 3` (`CriterionRange` with exact `lower`/`upper` floats and inward centavo `display_lower`/`display_upper` `Decimal` bounds via `ROUND_CEILING`/`ROUND_FLOOR` on `CalculationMemo`) |
| distância (ao limiar) | `distance` | Distance of each evaluated price (`n >= 3`) from the median in scale units: `\|ln(price) - median(ln(prices))\| / max(mad, MAD_FLOOR)` |
| usado | `used` | Status of an accepted usable price included in `mean`, `median`, and `min` (`CalculationPriceStatus.USED`) |
| desconsiderado | `discarded` | Status of an outlier price automatically excluded from `mean`, `median`, and `min` when `n >= 5` (`CalculationPriceStatus.DISCARDED`) |
| sinalizado | `flagged` | Status of a possible outlier price marked when `n` is 3 or 4, remaining in the calculation (`CalculationPriceStatus.FLAGGED`) |
| desconsiderado pela servidora | `manually_disregarded` | Recorded operator decision on `ScreeningDecision` (`manually_disregarded = True`) excluding a price from the calculation after single-pass screening (`CalculationPriceStatus.MANUALLY_DISREGARDED`), persisting even if the candidate set changes |
| justificativa da desconsideração | `disregard_justification` | Mandatory non-blank free-text justification on `ScreeningDecision` explaining why the operator manually disregarded an accepted price |
| pendência da pesquisa | `PendingRequirement` | Missing item-level or survey-level prerequisite surfaced on the procurement detail page before closing the survey (`method_not_chosen`, `methodology_justification_missing`, `method_justification_missing`, `sample_justification_missing`, `no_prices_in_calculation`, `estimate_below_centavo`) |
| situação da pesquisa | `survey_situation` | What the process list says about each survey: not started, in progress, closed, or with an issued quotation map |
| impedimento da emissão | `IssueBlocker` | One reason why the quotation map cannot be issued yet, with the item it belongs to when there is one; the process page groups them by reason |
| resumo da estimação do item | `ItemEstimationSummary` | Per-item summary displayed on the procurement detail page, holding its `estimated_value` and pending requirements (`pending`, `pending_labels`) |
| resumo da estimação da contratação | `ProcurementEstimationSummary` | Survey-level and item-level estimation summaries (`survey_pending`, `survey_pending_labels`, `item_summaries`) for one `Procurement` |
| resumir estimação da contratação | `summarize_procurement_estimation` | Function that batch-computes `ProcurementEstimationSummary` for a `Procurement` |
| mapa de cotação | `QuotationMap` | The comparison sheet listing each accepted price and where it came from |
| mapa de cotação emitido | `IssuedQuotationMap` | Append-only database snapshot of an issued quotation map (version, issuance instant, user, `research_responsible`, `canonical_form` metadata, canonical JSON, SHA-256 digest, PDF bytes, PDF SHA-256, and `calculation_fingerprint`) |
| mapa assinado | `SignedQuotationMap` | The issued map signed with the certificate of the person, kept beside its version. Off by default: `QUOTATION_MAP_SIGNING_ENABLED=true` turns the signature on |
| carimbo de tempo do mapa de cotação | `QuotationMapTimestamp` | Separate timestamping record per `IssuedQuotationMap` storing OpenTimestamps `.ots` proof bytes, submission instant, confirmation instant, and confirmed Bitcoin block height |
| forma canônica | `canonical_form` | Deterministic accent-free Portuguese UTF-8 JSON representation (`mapa-de-cotacao` v1) hashed with SHA-256 and embedded in the PDF as `dados-da-pesquisa.json` |
| impressão do cálculo | `calculation_fingerprint` | SHA-256 digest of the survey calculation state (excluding version, salt, issuance instant, `research_responsible`, and `provenance`) used to detect post-issuance changes |
| responsável pela pesquisa | `research_responsible` | Required name and role (`nome e cargo`) of the public servant responsible for the price survey recorded on `IssuedQuotationMap` |
| procedência | `provenance` | Where a price comes from, resolved down to the original record |
| procedência do preço | `PriceProvenance` | Resolved PNCP provenance record for one calculation price (`agency`, control number, item number, result sequence, source item fields, portal and API URLs, and lookup timestamp), or `ProvenanceFailure` when unresolved |
| fornecedor vencedor | `Supplier` | Who won the item in the public purchase, as the document may show it: a company with name and CNPJ, a foreign supplier with the name, or only the fact that it is a natural person (`SupplierKind`) |
| planilha do tribunal | `court_spreadsheet` | The .xlsx with the columns and the closed list of units that the court of accounts imports, written from one issued quotation map |
| ata de registro de preços | `PriceRegistrationRecord` | A standing price agreement. A price taken from one skips the price survey |
| contrato vigente | `active_contract` | A contract still in force. Like a price registration record, it skips the survey |
| trilha de auditoria | `audit_trail` | Who decided what, when, and based on what |

### Public data

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| Portal Nacional de Contratações Públicas | `pncp` | The national public procurement portal, whose API is the data source. A proper noun, so it stays as is |
| registro bruto | `RawRecord` | An API response stored exactly as it was received |
| ingestão | `ingestion` | Bringing public data into the system |
| buscar (na API) | `fetch` | One request, or one run of requests, against the API. **Not** "collect": see below |
| amostra | `sample` | A real, small slice of public data, used for measurement |
| dados de demonstração | `demo_data` | Invented data for the prototype. **Not** "sample": see below |
| índice semântico | `semantic_index` | Where descriptions are stored as vectors, for search by meaning |
| item publicado | `PublicItem` | One item of a public purchase published in the PNCP, normalized from its raw records: description, unit, quantity, prices, date, agency, state and the PNCP key that is its provenance |
| chave do PNCP | `pncp_key` | What identifies an item in the PNCP: the agency's CNPJ, the year, the purchase sequence number and the item number |
| data de publicação | `published_on` | The date the purchase was published in the PNCP (`dataPublicacaoPncp`) |
| modalidade | `modality` | The procurement modality, such as electronic reverse auction (code 6) |
| material ou serviço | `item_kind` | Whether the item is a product or a service (`materialOuServico`), with the values `product` and `service` |
| preço unitário estimado | `estimated_unit_price` | The unit price the buying agency estimated before the purchase. Zero when the budget is secret |
| preço unitário homologado | `awarded_unit_price` | The unit price confirmed at homologation (*homologação*), the last act of the purchase. Not the earlier *adjudicação*. The price IN 65/2021 accepts as a reference |
| resultado do item | `item_result` | The PNCP record of an item's award (`/itens/{n}/resultados`), which carries the awarded price |
| orçamento sigiloso | `secret_budget` | An item whose estimated value is withheld. It is flagged per item, and its estimated price comes as zero, which is not a price and never enters a calculation |
| unidade da federação (UF) | `state` | The Brazilian state where the buying agency is |

### Daily index update

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| atualização diária do índice | `daily_index_update` | Scheduled daily pipeline (`update_daily_index`) that fetches a target day's PNCP purchases, builds their `PublicItem` rows, and indexes only that date slice in Qdrant |
| registro da atualização diária | `daily_index_log` | Append-only JSONL record per daily index update run stored outside the repository, recording target date, start/end timestamps, purchases/items/points counts, and failures without sensitive data |

### Semantic search and its evaluation

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| busca semântica | `semantic_search` | Finding candidates by meaning, under the mandatory structured filter |
| busca por palavra | `keyword_search` | Finding candidates by shared words. The mandatory baseline of the evaluation |
| modelo de representação | `embedding_model` | The model that turns a description into a vector |
| vetor | `embedding` | The vector a model produces for one description |
| filtro estruturado | `structured_filter` | Conditions applied outside the vector: the date window, which is mandatory, and optionally state, unit and item kind. Never learned, always enforced |
| janela de datas | `date_window` | The publication period a search is restricted to. IN 65/2021 bounds it |
| faixa de comparabilidade | `comparability_band` | The band a candidate falls in by similarity, the first key of the RF23 ranking |
| relatório de cotação | `QuotationReport` | The report of a past price survey from the commercial price bank, with the prices the operator chose |
| nome do item | `short_description` | Optional short item name on a `RequestedItem`, or the short item title from a `QuotationReport` block header |
| texto da consulta | `query_text` | The search or evaluation query composed from `short_description` and `description`, or rewritten by the operator in `ScreeningQuery` |
| estrato de comprimento | `length_stratum` | Descriptive R1 query stratum (`short` vs `long`) determined by whether any relevant item inside `C(q)` exceeds the Serafim token threshold (`length_strata` for the breakdown) |
| conjunto de avaliação | `evaluation_set` | The requested items of past price surveys, each with the public records the operator chose |
| gabarito | `ground_truth` | The public records the operator chose for an item, taken as relevant |
| preço escolhido | `chosen_price` | A price the operator chose in a past quotation report, with its source and the identifier that locates it |
| espaço de busca | `corpus` | The public items a search runs over |
| bateria | `benchmark` | Running every candidate search method against the evaluation set |
| subconjunto de ajuste | `tuning_split` | The part of the evaluation set where thresholds and parameters may be chosen |
| subconjunto de medição | `measurement_split` | The part of the evaluation set that is only measured, after every threshold is fixed |
| linha de base (da busca) | `baseline` | The search method every other method is compared with: keyword search |
| linha de base de esforço | `effort_baseline` | The time and effort of the current process, measured before the operator uses the system (R3). Not the same as `baseline` |
| limiar de aceitação | `acceptance_threshold` | The value a result must reach to count as achieved, fixed before measuring (C11) |

### Timing session (R3)

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| sessão de tempo | `timing_session` | The live timed session with the municipal clerk that decides R3 |
| condição: sistema ou ferramenta atual | `condition` (`system` / `current_tool`) | Which tool the clerk uses for an item: our `system` or the `current_tool` (commercial price database) |
| candidato examinado | `examined_candidate` | A search result opened for inspection, marked, or unmarked by the clerk during the timing session |
| sem preço | `no_price` | Outcome when the clerk gives up on finding usable reference prices for an item; its active time until giving up stays in the decisive analysis |
| bloco e par | `block` and `pair` | Contiguous group of at most 3 items (`MAX_BLOCK_ITEMS`) under the same condition within a procurement (`block`), and a matched pair of one `system` block and one `current_tool` block from the same procurement (`pair`, or solo when unpartnered) |
| ensaio | `rehearsal` | Practice run (`--rehearsal` / `ENSAIO` banner) whose exported files are refused by the decisive R3 analysis |
| tempo ativo | `active_seconds` | Active seconds spent on a timed item from `Iniciar` to completion or giving up, excluding paused intervals and post-prompt confirmation |
| preços escolhidos | `prices_chosen` | Non-negative integer count of prices selected by the clerk for an item (`0` when `no_price`) |
| atingiu três preços | `reached_three` | Boolean indicator (`prices_chosen >= 3`) recording whether the regulatory three-price target was reached |
| intervalo com página fechada | `closed_gap` | System-recorded pause event when a running item is reopened more than 60 s after the last alive heartbeat (`last_alive_epoch_ms`) |
| intervalo de suspensão | `suspended_gap` | System-recorded pause event when `Date.now()` outpaces same-boot `performance.now()` (`Δepoch − Δperf > 60 s`) between heartbeats while the item is running without reload |
| itens longos | `long_items` | Sorted list of plan indices whose `active_seconds` exceeds 1,800 s, surfaced as an analysis warning without altering calculations |
| itens com intervalo automático | `gap_items` | Sorted list of plan indices whose recorded events contain `closed_gap` or `suspended_gap`, surfaced as an analysis warning without altering calculations |
| método do intervalo | `interval_method` | Method used to compute R3 timing confidence intervals (`"t_on_log_time"` — Student's t interval on log-transformed active times) |
| graus de liberdade | `degrees_of_freedom` | Residual degrees of freedom (`n - num_nonempty_cells`) across `(procurement, condition)` cells in the R3 timing analysis |
| variância residual logarítmica | `log_residual_variance` | Pooled within-cell variance `s²` of `ln(active_seconds)` across `(procurement, condition)` cells |
| tamanhos das células | `strata_sizes` | Per-`(procurement, condition)` item counts recorded in the R3 timing analysis |
| sorteio da sessão de tempo | `timing_session_draw` | Stratified reproducible draw of 40 items from `measurement_split` (excluding judged and price-guess items) for the R3 timing session |
| cadastro da sessão de tempo | `timing_session_registration` | Command (`register_timing_session_items`) creating `Procurement` and `RequestedItem` rows from `cadastro.json` via `RequestedItemForm` |
| palpite de preço | `price_guess` | Expected price guessed by the clerk for an already-quoted item without consulting any tool, measured after the timed items |
| sorteio dos palpites | `price_guess_draw` | Stratified reproducible draw of 20 items from the evaluation set (excluding the 06/12 judgment sample) for the price-guess step |
| folha da sessão | `session_sheet` | Operator-facing sheet listing only order number, description, unit, and quantity (no prices or identifiers) |
| âncora de pontuação | `scoring_anchor` | Reference table linking each drawn item's order number, item identifier, quotation report, and geometric-mean anchor of its chosen prices |

### Field test (C40)

The January field test measures the real quotations as they arrive. It describes the time and never decides R3; the R3 decision stays with the timing session.

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| teste de campo | `field_test` | Descriptive timing of the real price quotations in January, alternating the `system` and `current_tool` conditions by whole procurement. It reports the numbers and never accepts or refutes anything |
| sorteio do teste de campo | `field_test_draw` | Seeded draw (`draw_field_test_start`) of the condition of the first quotation only; the following quotations alternate. The draw file records the seed, the algorithm, the drawn condition and the date |
| condição no campo | `condition` (`system` / `current_tool`) | Which tool a quotation used: `system` or `current_tool`, the commercial price database. It is the timing session's vocabulary, imported from `VALID_CONDITIONS`, not a second one |
| cotação do campo | `survey` (entry of `surveys`) | One real quotation in the field-test log. Its dates come from its `PriceSurvey` when it is given by `procurement_id`, or from dates typed in the log |
| ordem da cotação | `order` | Position of a quotation in the sequence of the field test; the alternation and the draw are checked against it |
| número de itens da cotação | `item_count` | Number of requested items of the procurement (`RequestedItem` rows, or the count typed in the log) |
| tempo corrido | `elapsed_hours` | Wall-clock hours from `started_at` to `closed_at`, with no discount for nights, weekends or pauses |
| tempo por item | `hours_per_item` | `elapsed_hours` divided by `item_count` |
| média geométrica do tempo por item | `geometric_mean_hours_per_item` | `exp` of the mean of `ln(hours_per_item)` over the closed quotations of one condition; computed only with at least two closed quotations |
| razão do campo | `ratio_system_over_current_tool` | Geometric mean of `system` divided by the geometric mean of `current_tool`, shown next to the points |
| fonte da data | `date_source` | Where the dates come from: `system_record` (our own price survey record, assigned by the code only), `price_bank` (the commercial price database, which records the time automatically) or `message` (the clerk's WhatsApp message). A hand-typed `system` quotation can only use `message` |
| cotação aberta | `status` = `open` | A quotation without `closed_at`; it is listed with `null` hours and left out of the averages |
| correção bloqueante | `fixes` | Blocking correction made during the field test (C38), recorded with its date, the affected quotation `order` and a reason. It is reported next to the numbers and does not change them |

### January weekends timing (C52)

Controlled two-weekend measurement of new queue-ordered procurements where each drawn item is timed in both tools across Saturday and Sunday (`C52`).

| Portuguese | Identifier | Meaning |
| --- | --- | --- |
| medição dos fins de semana | `weekend_timing` | Controlled measurement across up to two weekends comparing the same items in `system` and `current_tool` over Saturday and Sunday, never deciding R3 |
| sorteio dos fins de semana | `weekend_timing_draw` | Seeded reproducible draw (`draw_weekend_items`) taking up to 20 queue-ordered items, splitting into balanced `weekend_group` sets `A` and `B`, and ordering Saturday and Sunday blocks independently |
| grupo do fim de semana | `weekend_group` (`"A"` / `"B"`) | One of the two balanced groups an item is assigned to for a weekend: `A` uses `current_tool` on Saturday and `system` on Sunday; `B` uses `system` on Saturday and `current_tool` on Sunday |
| dia do fim de semana | `weekend_day` (`"saturday"` / `"sunday"`) | Which day of a weekend a plan or export belongs to |
| plano do fim de semana | `weekend_timing_plan` | Seeded day plan JSON (`plano-sabado.json` or `plano-domingo.json`, plus combined `plano-fim-de-semana.json`) retaining `seed`, `input_sha256`, `weekend_day`, `weekend_group`, and `plan_sha256` |
| amostra pareada | `paired_sample` | The subset of drawn items completed in both `system` and `current_tool`; items missing in either day leave every weekend metric |
| análise dos fins de semana | `weekend_timing_analysis` | Weekend evaluation (`analyze_weekends`) producing the JSON summary and Portuguese text report from one or two weekends' plans and exports |
| razão conjunta | `joint_ratio` | Simple mean of the `(weekend, weekend_group)` paired log-contrast cell means back-transformed to `system / current_tool`, omitted when Saturday and Sunday ratios fall on `opposite_sides_of_one` |
| lados opostos de 1 | `opposite_sides_of_one` | Strict condition `(saturday_ratio < 1 and sunday_ratio > 1) or (saturday_ratio > 1 and sunday_ratio < 1)` (exact `1` is on neither side), under which `joint_ratio` and its `ci_95` are omitted as a summary |
| razão do segundo dia | `second_day_ratio` | Descriptive ratio of geometric means `sunday / saturday` within each tool (`system` and `current_tool`), mixing learning and item difficulty |
| valores estimados | `estimated_values` | Optional per-item `(current_tool, system)` estimated price pairs (`--estimated-values`) summarized as geometric-mean ratio (`system / current_tool`) over the `paired_sample` items having both values |

## Names to avoid

Some translations look right and collide with something else.

| Avoid | Because | Use instead |
| --- | --- | --- |
| `collection` for gathering data | In Qdrant, a *collection* is where vectors live. The same word for two things would make the code ambiguous | `fetch`, `ingestion` |
| `sample` for invented data | `sample` already means a slice of **real** public data. Mixing the two hides which numbers are measured and which are made up | `demo_data` |
| `fixtures` for invented data | In Django, *fixtures* are files loaded into the database, which is a different mechanism | `demo_data` |
| `process` for a procurement case | It reads as an operating-system process | `Procurement` |
| `homologated` for the awarded price | Not an English word in this sense | `awarded_unit_price` |
| `test_set` or `test_split` for the measured split | In this project `test` already names the code that checks code | `measurement_split` |
