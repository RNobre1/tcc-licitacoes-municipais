"""Query text composition shared by semantic search and evaluation."""


def compose_query_text(
    short_description: str | None,
    description: str | None,
) -> str:
    """Compose evaluation query_text from item short_description and specification.

    Prepend short_description to description separated by a single space when
    short_description is non-empty and not already contained in description
    (case-insensitive).
    """
    item_name = "" if short_description is None else str(short_description).strip()
    specification = "" if description is None else str(description).strip()
    if not item_name:
        return specification
    if not specification:
        return item_name
    if item_name.lower() in specification.lower():
        return specification
    return f"{item_name} {specification}"
