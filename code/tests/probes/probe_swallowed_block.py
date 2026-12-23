"""Probe for test_network_guard: swallows the network error as production code could.

The name does not match test_*.py, so the regular suite does not collect this file; it runs
only when the guard test calls it by path.
"""

import contextlib

import httpx


def test_error_swallowed_by_the_code_under_test():
    with contextlib.suppress(httpx.HTTPError):
        httpx.get("https://pncp.gov.br/", timeout=2.0, trust_env=False)
