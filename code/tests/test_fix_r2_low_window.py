"""Review round 2, item 6: in a short window (200% zoom of a notebook, 683x384) the sticky header
covers the list. Below 481 px of height the header is static, and the column and the scroll margin
stop counting the header; from 481 px on the rules are the same as before."""

import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "static" / "css" / "app.css"


def _block(css: str, opening: str) -> str:
    """The text of the first block that starts with `opening`, braces included."""
    start = css.index(opening)
    depth = 0
    for index in range(css.index("{", start), len(css)):
        if css[index] == "{":
            depth += 1
        elif css[index] == "}":
            depth -= 1
            if depth == 0:
                return css[start : index + 1]
    raise AssertionError(f"unclosed block {opening}")


def _short_window_rules() -> str:
    css = CSS.read_text(encoding="utf-8")
    matches = [m.start() for m in re.finditer(r"@media[^{]*\(max-height: 480px\)", css)]
    assert matches, "no rule for windows of 480 px of height or less"
    return "\n".join(_block(css[m:], "@media") for m in matches)


def test_the_header_is_static_in_a_short_window():
    rules = _short_window_rules()

    assert re.search(r"\.page-screening \.site-header\s*\{[^}]*position:\s*static", rules)


def test_the_scroll_margin_and_the_column_stop_counting_the_header():
    rules = _short_window_rules()

    assert re.search(r"html:has\(\.page-screening\)\s*\{[^}]*scroll-padding-top:\s*1rem", rules)
    assert "screening-aside" in rules
    assert re.search(r"\.screening-aside\s*\{[^}]*top:\s*1rem", rules)
