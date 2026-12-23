import pytest

from pricing.formatting import item_description_beyond_name


@pytest.mark.parametrize(
    ("description", "name", "expected"),
    [
        ("Projetor multimídia de 3000 lúmens", "Projetor multimídia", "de 3000 lúmens"),
        (
            "Papel sulfite A4 branco, resma com 500 folhas",
            "Papel sulfite A4 branco",
            "resma com 500 folhas",
        ),
        ("Papel sulfite A4 branco - resma", "Papel sulfite A4 branco", "resma"),
    ],
)
def test_text_after_the_name_is_returned_without_separators(description, name, expected):
    assert item_description_beyond_name(description, name) == expected


def test_description_equal_to_name_ignoring_case_and_spacing_leaves_nothing():
    assert item_description_beyond_name("  papel   SULFITE a4 ", "Papel sulfite A4") == ""


def test_a_longer_word_that_starts_with_the_name_is_not_a_repetition():
    assert item_description_beyond_name("Papel A42 branco", "Papel A4") == "Papel A42 branco"


def test_description_not_starting_with_the_name_is_returned_whole():
    assert item_description_beyond_name("Caneta azul", "Papel A4") == "Caneta azul"


def test_missing_name_returns_the_description():
    assert item_description_beyond_name("Caneta azul", "") == "Caneta azul"
    assert item_description_beyond_name("Caneta azul", None) == "Caneta azul"


def test_description_with_only_the_name_and_separators_leaves_nothing():
    assert item_description_beyond_name("Papel A4 -", "Papel A4") == ""


@pytest.mark.parametrize(
    ("description", "name", "expected"),
    [
        ("Freezer -20 °C vertical", "Freezer", "-20 °C vertical"),
        ("Agulha ,5 mm", "Agulha", ",5 mm"),
        ("Papel A4 - 500 folhas", "Papel A4", "500 folhas"),
    ],
)
def test_a_sign_attached_to_a_number_is_not_a_separator(description, name, expected):
    assert item_description_beyond_name(description, name) == expected
