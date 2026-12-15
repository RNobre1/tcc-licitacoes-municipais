from pathlib import Path

from django.conf import settings
from django.core.checks import run_checks
from django.test import override_settings
from django.utils.crypto import get_random_string

from config.environment import load_security_environment


def test_deploy_checks_pass_with_only_approved_silenced_warnings():
    prod_env = {
        "CSRF_TRUSTED_ORIGINS": "https://machine-name.tailnet-name.ts.net",
    }
    security_settings = load_security_environment(prod_env, debug=False)
    strong_secret_key = get_random_string(64)

    with override_settings(
        DEBUG=False,
        SECRET_KEY=strong_secret_key,
        ALLOWED_HOSTS=["machine-name.tailnet-name.ts.net"],
        **security_settings,
    ):
        issues = run_checks(include_deployment_checks=True)

    unsilenced_ids = [issue.id for issue in issues if not issue.is_silenced()]
    assert unsilenced_ids == []
    assert settings.SILENCED_SYSTEM_CHECKS == [
        "security.W005",
        "security.W008",
        "security.W021",
    ]


def test_makefile_defines_check_deploy_target():
    makefile = (Path(__file__).resolve().parent.parent / "Makefile").read_text(encoding="utf-8")
    assert "check-deploy:" in makefile
    assert "manage.py check --deploy --fail-level WARNING" in makefile
