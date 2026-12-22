from html.parser import HTMLParser


def assert_leading_td_oob_forms_wrapped_in_template(html: str) -> None:
    """Assert leading-<td> htmx responses wrap #estimate-panel and OOB <form>s in <template>."""

    class _Parser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.template_depth = 0
            self.stack: list[str] = []
            self.first_tag: str | None = None
            self.panel_depths: list[int] = []
            self.unwrapped_forms: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            attr_map = dict(attrs)
            if self.first_tag is None:
                self.first_tag = tag
            if tag == "template":
                self.template_depth += 1
            if attr_map.get("id") == "estimate-panel":
                self.panel_depths.append(self.template_depth)
            if tag == "form" and self.template_depth == 0 and "td" not in self.stack:
                self.unwrapped_forms.append("->".join(self.stack) or "root")
            self.stack.append(tag)

        def handle_endtag(self, tag: str) -> None:
            while self.stack:
                top = self.stack.pop()
                if top == "template" and self.template_depth > 0:
                    self.template_depth -= 1
                if top == tag:
                    break

    parser = _Parser()
    parser.feed(html)
    parser.close()
    assert parser.first_tag == "td"
    assert parser.panel_depths and all(d >= 1 for d in parser.panel_depths), (
        f"Expected #estimate-panel inside <template> when response starts with <td>, "
        f"got depths {parser.panel_depths}"
    )
    assert not parser.unwrapped_forms, (
        f"Found top-level <form> outside <td> and <template>: {parser.unwrapped_forms}"
    )
