import re
from pathlib import Path

import pytest

CODE_DIR = Path(__file__).resolve().parent.parent
COMPOSE_FILE = CODE_DIR / "compose.yaml"
CODE_WORKFLOW_FILE = CODE_DIR.parent / ".github" / "workflows" / "code.yml"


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
