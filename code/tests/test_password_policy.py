import pytest
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


def test_a_password_has_at_least_eight_characters():
    """The author chose eight on 2026-12-29: the address exists only on the private network."""
    validate_password("k7rq2mzp")

    with pytest.raises(ValidationError, match="8"):
        validate_password("k7rq2mz")


@pytest.mark.parametrize("weak", ["password", "73051926"])
def test_a_common_or_all_digit_password_is_still_refused(weak):
    with pytest.raises(ValidationError):
        validate_password(weak)
