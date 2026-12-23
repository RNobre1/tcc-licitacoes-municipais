import ast
import datetime
import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.urls import reverse

from ingestion.models import PublicItem
from pricing import views
from pricing.estimation import EstimationMethod
from pricing.models import PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db

CODE_ROOT = Path(__file__).resolve().parents[1]


def _events():
    from pricing.models import ScreeningDecisionEvent

    return ScreeningDecisionEvent.objects.order_by("id")


def _make_item(*, procurement: Procurement | None = None) -> RequestedItem:
    proc = procurement or Procurement.objects.create(title="Processo sintético de eventos")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def _make_public_item(pk: int, *, awarded: str = "20.00") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Papel sulfite candidato {pk}",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(awarded),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def _serve(monkeypatch, pis: list[PublicItem]) -> None:
    """Serve the candidates read from the database, as the real search does."""
    ids = [pi.pk for pi in pis]
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [
            ScoredPublicItem(item=PublicItem.objects.get(pk=pk), score=0.9) for pk in ids
        ],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            len(pis),
            datetime.date.today(),
            datetime.date.today(),
            is_partial=False,
        ),
    )


def _decide(client, item: RequestedItem, pi: PublicItem, decision: str):
    return client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": decision, "item_id": item.id},
    )


def _disregard(client, item: RequestedItem, pi: PublicItem, justification: str):
    return client.post(
        reverse("pricing:disregard", args=[item.id, pi.id]),
        {"justification": justification},
    )


def _restore(client, item: RequestedItem, pi: PublicItem):
    return client.post(
        reverse("pricing:disregard", args=[item.id, pi.id]),
        {"action": "restore"},
    )


def test_accept_reject_accept_writes_three_events_in_order(logged_in_client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(8101)
    _serve(monkeypatch, [pi])

    assert _decide(logged_in_client, item, pi, "accept").status_code == 200
    assert _decide(logged_in_client, item, pi, "reject").status_code == 200
    assert _decide(logged_in_client, item, pi, "accept").status_code == 200

    events = list(_events().filter(candidate_id=pi.id))
    assert [event.action for event in events] == ["accept", "reject", "accept"]
    assert all(event.item_id == item.id for event in events)
    assert all(event.justification == "" for event in events)
    assert [event.decided_at for event in events] == sorted(event.decided_at for event in events)


def test_event_names_who_decided_and_the_latest_presentation_listing_the_candidate(
    logged_in_client, django_user_model, monkeypatch
):
    from pricing.models import ScreeningPresentation

    item = _make_item()
    pi_a = _make_public_item(8111)
    pi_b = _make_public_item(8112)
    _serve(monkeypatch, [pi_a, pi_b])
    logged_in_client.get(reverse("pricing:screening", args=[item.id]))
    first_presentation = ScreeningPresentation.objects.get(item=item)

    _serve(monkeypatch, [pi_b])
    logged_in_client.get(reverse("pricing:screening", args=[item.id]))
    second_presentation = ScreeningPresentation.objects.filter(item=item).order_by("id").last()

    _decide(logged_in_client, item, pi_a, "accept")
    _decide(logged_in_client, item, pi_b, "accept")

    viewer = django_user_model.objects.get(username="field-user")
    event_a = _events().get(candidate_id=pi_a.id)
    event_b = _events().get(candidate_id=pi_b.id)
    assert event_a.decided_by == viewer
    assert event_a.presentation_id == first_presentation.id
    assert event_b.presentation_id == second_presentation.id
    assert event_b.recorded_item_id == item.id
    assert event_b.item_short_description == "Papel sulfite"


def test_each_event_points_to_the_presentation_of_the_user_who_decided(
    logged_in_client, django_user_model, monkeypatch
):
    from django.test import Client

    from pricing.models import ScreeningPresentation

    item = _make_item()
    pi = _make_public_item(8121)
    _serve(monkeypatch, [pi])
    url = reverse("pricing:screening", args=[item.id])
    logged_in_client.get(url)
    own = ScreeningPresentation.objects.get(item=item)

    other = django_user_model.objects.create_user(username="segunda-servidora")
    other_client = Client()
    other_client.force_login(other)
    other_client.get(url)
    newer = ScreeningPresentation.objects.get(item=item, presented_to=other)
    assert newer.id > own.id

    # The first user decides after the second one's newer list already shows the candidate.
    _decide(logged_in_client, item, pi, "accept")
    _decide(other_client, item, pi, "reject")

    first, second = list(_events().filter(candidate_id=pi.id))
    assert first.decided_by.username == "field-user"
    assert first.presentation_id == own.id
    assert second.decided_by == other
    assert second.presentation_id == newer.id


def test_decision_without_any_presentation_has_no_presentation(logged_in_client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(8121)
    _serve(monkeypatch, [pi])

    _decide(logged_in_client, item, pi, "accept")

    assert _events().get(candidate_id=pi.id).presentation_id is None


def test_repeating_an_action_that_changes_nothing_writes_no_event(logged_in_client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(8131)
    _serve(monkeypatch, [pi])

    _decide(logged_in_client, item, pi, "accept")
    _decide(logged_in_client, item, pi, "accept")
    _decide(logged_in_client, item, pi, "reject")
    _decide(logged_in_client, item, pi, "reject")

    assert [event.action for event in _events().filter(candidate_id=pi.id)] == [
        "accept",
        "reject",
    ]


def test_refused_requests_write_no_event(logged_in_client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(8141)
    _serve(monkeypatch, [pi])

    assert _decide(logged_in_client, item, pi, "maybe").status_code == 400
    assert (
        logged_in_client.post(
            reverse("pricing:decide", args=[999999]),
            {"decision": "accept", "item_id": item.id},
        ).status_code
        == 404
    )
    assert _disregard(logged_in_client, item, pi, "   ").status_code == 400
    assert _restore(logged_in_client, item, pi).status_code == 400
    assert not _events().exists()


def test_disregard_again_with_the_same_justification_writes_no_event(logged_in_client, monkeypatch):
    proc = Procurement.objects.create(title="Aquisição sintética de eventos")
    item = _make_item(procurement=proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pis = [_make_public_item(8151, awarded="10.00"), _make_public_item(8152, awarded="10.00")]
    pis.append(_make_public_item(8153, awarded="10.00"))
    outlier = _make_public_item(8154, awarded="50.00")
    pis.append(outlier)
    _serve(monkeypatch, pis)
    for pi in pis:
        _decide(logged_in_client, item, pi, "accept")

    _disregard(logged_in_client, item, outlier, "Preço fora da realidade local.")
    _disregard(logged_in_client, item, outlier, "Preço fora da realidade local.")
    _restore(logged_in_client, item, outlier)
    _restore(logged_in_client, item, outlier)

    actions = [
        (event.action, event.justification) for event in _events().filter(candidate_id=outlier.id)
    ]
    assert actions == [
        ("accept", ""),
        ("disregard", "Preço fora da realidade local."),
        ("restore", ""),
    ]


def test_decision_and_event_are_written_in_one_transaction(logged_in_client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(8161)
    _serve(monkeypatch, [pi])
    from pricing.models import ScreeningDecisionEvent

    def refuse(**kwargs):
        raise RuntimeError("falha simulada na escrita do evento")

    monkeypatch.setattr(ScreeningDecisionEvent.objects, "create", refuse)

    with pytest.raises(RuntimeError, match="falha simulada"):
        _decide(logged_in_client, item, pi, "accept")

    assert not ScreeningDecision.objects.filter(item=item, candidate_id=pi.id).exists()


def test_timeline_is_reconstructed_from_the_two_tables_alone(
    logged_in_client, django_user_model, monkeypatch
):
    from pricing.models import ScreeningPresentation

    item = _make_item()
    pi_a = _make_public_item(8171, awarded="26.50")
    pi_b = _make_public_item(8172, awarded="18.00")
    _serve(monkeypatch, [pi_a, pi_b])
    logged_in_client.get(reverse("pricing:screening", args=[item.id]))
    _decide(logged_in_client, item, pi_a, "accept")
    _decide(logged_in_client, item, pi_b, "reject")

    # The base changes after the decision: a new list, and a new price for candidate A.
    PublicItem.objects.filter(pk=pi_a.pk).update(awarded_unit_price=Decimal("99.00"))
    _serve(monkeypatch, [pi_b])
    logged_in_client.get(reverse("pricing:screening", args=[item.id]), {"expected_price": "30"})

    # Only the two tables from here on: no search, no Qdrant, no PublicItem reads.
    def no_search(**kwargs):
        raise AssertionError("the timeline must not search again")

    monkeypatch.setattr(views, "search_function", no_search)

    shown = [
        (
            presentation.id,
            [
                (entry["position"], entry["candidate_id"], entry["price"])
                for entry in presentation.candidates
            ],
        )
        for presentation in ScreeningPresentation.objects.filter(item=item).order_by("id")
    ]
    viewer_id = django_user_model.objects.get(username="field-user").id
    decided = [
        (event.candidate_id, event.action, event.decided_by_id, event.presentation_id)
        for event in _events().filter(item=item)
    ]

    first_presentation, second_presentation = [presentation_id for presentation_id, _ in shown]
    assert shown[0][1] == [(1, pi_a.id, "26.5"), (2, pi_b.id, "18")]
    assert shown[1][1] == [(1, pi_b.id, "18")]
    assert decided == [
        (pi_a.id, "accept", viewer_id, first_presentation),
        (pi_b.id, "reject", viewer_id, first_presentation),
    ]


def test_guard_every_decision_change_goes_through_change_screening_decision():
    """Production code changes a screening decision only in the one shared function.

    Each production module is read as an AST. A call is flagged when its receiver names a
    decision model, a reverse accessor (`screening_decisions`, `screening_decision_events`), or an
    alias of either: an `import ... as` name, or a plain assignment such as
    `Alias = ScreeningDecision`. Flagged calls are the write methods of the ORM and the decision
    methods of the model, the ScreeningDecision constructor, and raw SQL that writes the table.

    Limit: a write on an instance held in a variable (`linha = ...` then `linha.save()`) is not
    flagged, because that needs type inference. Review of new call sites is what covers it.
    """
    allowed = {("pricing/screening_audit.py", "change_screening_decision")}
    decision_writers = {"record", "disregard", "restore_disregarded"}
    orm_writers = {
        "create",
        "bulk_create",
        "update",
        "update_or_create",
        "get_or_create",
        "delete",
        "save",
        "bulk_update",
        "raw",
    }
    decision_names = {"ScreeningDecision", "screening_decisions"}
    event_names = {"ScreeningDecisionEvent", "screening_decision_events"}
    model_names = {"ScreeningDecision", "ScreeningDecisionEvent"}
    raw_sql = re.compile(
        r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+pricing_screeningdecision\b", re.I
    )
    offenders: list[str] = []

    def chain_names(node: ast.AST) -> list[str]:
        names: list[str] = []
        while True:
            if isinstance(node, ast.Attribute):
                names.append(node.attr)
                node = node.value
            elif isinstance(node, ast.Call):
                node = node.func
            elif isinstance(node, ast.Name):
                names.append(node.id)
                return names
            else:
                return names

    def last_name(node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None

    def aliases_of(tree: ast.AST) -> dict[str, str]:
        found: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for imported in node.names:
                    if imported.name in model_names and imported.asname:
                        found[imported.asname] = imported.name
            elif isinstance(node, ast.Assign) and last_name(node.value) in model_names:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        found[target.id] = last_name(node.value)
        return found

    class Scanner(ast.NodeVisitor):
        def __init__(self, relative: str, aliases: dict[str, str]):
            self.relative = relative
            self.aliases = aliases
            self.scope: list[str] = []

        def _visit_scope(self, node):
            self.scope.append(node.name)
            self.generic_visit(node)
            self.scope.pop()

        visit_FunctionDef = _visit_scope
        visit_AsyncFunctionDef = _visit_scope
        visit_ClassDef = _visit_scope

        def _allowed_here(self) -> bool:
            return (self.relative, self.scope[-1] if self.scope else "") in allowed

        def _resolved(self, node: ast.AST) -> set[str]:
            return {self.aliases.get(name, name) for name in chain_names(node)}

        def visit_Call(self, node: ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Name)
                and self.aliases.get(func.id, func.id) == "ScreeningDecision"
            ):
                self._flag(node, "ScreeningDecision(...) constructed")
            elif isinstance(func, ast.Attribute):
                names = self._resolved(func.value)
                if names & decision_names and (
                    func.attr in decision_writers or func.attr in orm_writers
                ):
                    self._flag(node, f"screening decision write: {func.attr}")
                if names & event_names and func.attr in orm_writers:
                    self._flag(node, f"screening decision event write: {func.attr}")
            self.generic_visit(node)

        def visit_Constant(self, node: ast.Constant):
            if isinstance(node.value, str) and raw_sql.search(node.value):
                self._flag(node, "raw SQL writes pricing_screeningdecision")

        def _flag(self, node: ast.AST, what: str):
            if self._allowed_here():
                return
            where = ".".join(self.scope) or "<module>"
            offenders.append(f"{self.relative}:{node.lineno} {where}: {what}")

    for path in sorted(CODE_ROOT.rglob("*.py")):
        relative = path.relative_to(CODE_ROOT).as_posix()
        parts = set(path.relative_to(CODE_ROOT).parts)
        if parts & {"tests", "migrations", ".venv", "__pycache__"}:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        Scanner(relative, aliases_of(tree)).visit(tree)

    assert offenders == []


@pytest.mark.parametrize(
    "source",
    [
        "def ship(item):\n    item.screening_decisions.update(decision='accept')\n",
        "def ship(item):\n    item.screening_decisions.create(candidate_id=1)\n",
        "def ship(item):\n    item.screening_decision_events.create(candidate_id=1)\n",
        "from pricing.models import ScreeningDecision as SD\n\n"
        "def ship():\n    SD.objects.create(candidate_id=1)\n",
        "from pricing.models import ScreeningDecision\n\n"
        "Alias = ScreeningDecision\n\n"
        "def ship():\n    Alias.objects.filter(candidate_id=1).delete()\n",
    ],
)
def test_guard_sees_reverse_accessors_and_aliases_of_the_decision_models(
    tmp_path, monkeypatch, source
):
    (tmp_path / "pricing").mkdir()
    (tmp_path / "pricing" / "planted.py").write_text(source, encoding="utf-8")
    monkeypatch.setitem(globals(), "CODE_ROOT", tmp_path)

    with pytest.raises(AssertionError):
        test_guard_every_decision_change_goes_through_change_screening_decision()


def test_guard_allows_reading_the_decisions_through_the_reverse_accessor(tmp_path, monkeypatch):
    (tmp_path / "pricing").mkdir()
    (tmp_path / "pricing" / "planted.py").write_text(
        "def show(item):\n    return item.screening_decisions.filter(candidate_id=1).first()\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(globals(), "CODE_ROOT", tmp_path)

    test_guard_every_decision_change_goes_through_change_screening_decision()
