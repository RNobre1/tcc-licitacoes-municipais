import re
from pathlib import Path

import pytest

CODE_DIR = Path(__file__).resolve().parent.parent
COMPOSE_FILE = CODE_DIR / "compose.yaml"
WORKFLOWS_DIR = CODE_DIR.parent / ".github" / "workflows"
CODE_WORKFLOW_FILE = WORKFLOWS_DIR / "code.yml"

# Integration candidates are pushed as `int/<name>`, so the gates run before the merge to master.
GATED_PUSH_BRANCHES = {"master", "int/**"}


def extract_images(yaml_text: str) -> list[str]:
    """Return every uncommented `image:` value declared in a YAML file."""
    return re.findall(r"^\s*image:\s*[\"']?([^\s\"'#]+)[\"']?", yaml_text, flags=re.MULTILINE)


def extract_port_mappings(yaml_text: str) -> list[str]:
    """Return every `host:container` port mapping inside `ports:` blocks."""
    mappings: list[str] = []
    ports_indent: int | None = None

    for raw_line in yaml_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if ports_indent is not None:
            if indent <= ports_indent and not stripped.startswith("-"):
                ports_indent = None
            else:
                match = re.match(
                    r"^-\s*[\"']?(?:[0-9.]+:)?(\d+:\d+)[\"']?(?:\s*#.*)?$",
                    stripped,
                )
                if match:
                    mappings.append(match.group(1))
                continue

        if re.match(r"^ports:\s*(?:#.*)?$", stripped):
            ports_indent = indent

    return mappings


def extract_push_branches(workflow_text: str) -> set[str]:
    """Return the branch filters of the `push:` trigger, declared as an inline list."""
    match = re.search(
        r"^  push:\s*\n(?:    #.*\n)*    branches:\s*\[([^\]]*)\]",
        workflow_text,
        flags=re.MULTILINE,
    )
    if match is None:
        has_push_trigger = re.search(
            r"^(?:on:.*\bpush\b|\s+(?:-\s*)?push\b)", workflow_text, flags=re.MULTILINE
        )
        assert not has_push_trigger, (
            "Cannot read the push filter: declare it right under `push:` as `branches: [a, b]`"
        )
        return set()
    return {branch.strip().strip("\"'") for branch in match.group(1).split(",") if branch.strip()}


def assert_workflow_matches_compose(workflow_text: str, compose_text: str) -> None:
    """Assert every image and port mapping in workflow_text appears in compose_text."""
    workflow_images = extract_images(workflow_text)
    assert workflow_images, "Expected at least one image in workflow"
    compose_images = set(extract_images(compose_text))
    unexpected_images = sorted(set(workflow_images) - compose_images)
    assert not unexpected_images, f"Workflow images do not match compose.yaml: {unexpected_images}"

    workflow_ports = extract_port_mappings(workflow_text)
    assert workflow_ports, "Expected at least one port mapping in workflow"
    compose_ports = set(extract_port_mappings(compose_text))
    unexpected_ports = sorted(set(workflow_ports) - compose_ports)
    assert not unexpected_ports, (
        f"Workflow port mappings do not match compose.yaml: {unexpected_ports}"
    )


def test_code_workflow_images_and_ports_match_compose():
    """Every service image and port mapping in code.yml must match compose.yaml."""
    assert COMPOSE_FILE.is_file(), f"compose.yaml not found at {COMPOSE_FILE}"
    assert CODE_WORKFLOW_FILE.is_file(), f"code.yml not found at {CODE_WORKFLOW_FILE}"

    assert_workflow_matches_compose(
        CODE_WORKFLOW_FILE.read_text(encoding="utf-8"),
        COMPOSE_FILE.read_text(encoding="utf-8"),
    )


def test_workflow_compose_guard_rejects_mismatched_image_and_port():
    """Counterproof: drifted image tag (e.g. postgres:18.5) or port mapping fails."""
    compose_text = COMPOSE_FILE.read_text(encoding="utf-8")
    workflow_text = CODE_WORKFLOW_FILE.read_text(encoding="utf-8")

    drifted_image = workflow_text.replace("postgres:18.6", "postgres:18.5", 1)
    with pytest.raises(AssertionError, match=r"postgres:18\.5"):
        assert_workflow_matches_compose(drifted_image, compose_text)

    drifted_port = workflow_text.replace("5433:5432", "5434:5432", 1)
    with pytest.raises(AssertionError, match=r"5434:5432"):
        assert_workflow_matches_compose(drifted_port, compose_text)


def test_every_gate_runs_on_master_and_on_integration_candidates():
    """A workflow that gates master must also gate `int/**`, before the merge."""
    branches_by_workflow = {
        workflow.name: extract_push_branches(workflow.read_text(encoding="utf-8"))
        for workflow in sorted(WORKFLOWS_DIR.glob("*.y*ml"))
    }
    gates = {name: found for name, found in branches_by_workflow.items() if "master" in found}

    assert "code.yml" in gates, f"code.yml no longer runs on master: {branches_by_workflow}"
    missing = {
        name: sorted(GATED_PUSH_BRANCHES - found)
        for name, found in gates.items()
        if not found >= GATED_PUSH_BRANCHES
    }
    assert not missing, f"Workflows that skip integration candidates: {missing}"


def test_push_branches_are_read_only_from_the_push_trigger():
    """Counterproof: a filter that exists only on `pull_request` does not count."""
    workflow_text = (
        'on:\n  push:\n    branches: [master]\n  pull_request:\n    branches: [master, "int/**"]\n'
    )

    assert extract_push_branches(workflow_text) == {"master"}


@pytest.mark.parametrize(
    "trigger",
    [
        "on:\n  push:\n    branches:\n      - master\n",
        "on:\n  push:\n    paths: [code/**]\n    branches: [master]\n",
        "on:\n    push:\n        branches: [master]\n",
        "on:\n  push:\n  pull_request:\n",
        "on: [push]\n",
        "on:\n  - push\n",
    ],
)
def test_unreadable_push_filter_fails_instead_of_skipping_the_workflow(trigger):
    """A push trigger the guard cannot read must fail, or the workflow leaves the guard unseen."""
    with pytest.raises(AssertionError, match="push"):
        extract_push_branches(trigger)


def test_workflow_without_push_trigger_has_no_push_branches():
    """A commented trigger or a `git push` step is not a push trigger."""
    workflow_text = (
        "on:\n  # push:\n  workflow_dispatch:\njobs:\n  a:\n    steps:\n      - run: git push\n"
    )

    assert extract_push_branches(workflow_text) == set()
