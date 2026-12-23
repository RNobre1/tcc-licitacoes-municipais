"""Probe de test_network_guard: engole o erro de rede como um código de produção poderia.

O nome não casa com test_*.py, então a suíte normal não coleta este arquivo; ele só
roda quando o teste de prova o chama explicitamente.
"""

import contextlib

import httpx


def test_error_swallowed_by_the_code_under_test():
    with contextlib.suppress(httpx.HTTPError):
        httpx.get("https://pncp.gov.br/", timeout=2.0, trust_env=False)
