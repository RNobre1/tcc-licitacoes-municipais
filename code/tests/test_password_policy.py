import pytest
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


def test_minimum_password_length_is_twelve():
    with pytest.raises(ValidationError):
        validate_password("k9!mQp2#xRz")  # 11 uncommon characters

    validate_password("k9!mQp2#xRz4")  # 12 uncommon characters
