"""Bloqueio de rede externa durante a suíte de testes.

Com o guarda instalado, uma conexão Python a destino que não seja loopback nem um host
configurado (banco e Qdrant) levanta ExternalNetworkBlocked. A barreira fica na resolução
de nomes (socket.getaddrinfo) e no connect de socket, então valem threads, urllib, httpx
e qualquer biblioteca que use o módulo socket.

O código de produção pode capturar erros de rede (por exemplo, para registrar falha de
cache). Por isso cada tentativa bloqueada também é anotada aqui, e a fixture do conftest
falha o teste no teardown mesmo quando a exceção foi engolida.

Limite: o libpq (driver do PostgreSQL) abre o próprio socket em C e não passa por aqui.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import threading
from collections.abc import Mapping
from urllib.parse import urlsplit

DEFAULT_DATABASE_HOST = "127.0.0.1"
DEFAULT_QDRANT_URL = "http://127.0.0.1:6333"
_LOOPBACK_NAMES = frozenset({"localhost"})


class ExternalNetworkBlocked(ConnectionError):
    """Tentativa de conexão a um destino externo durante os testes."""

    def __init__(self, destination: str) -> None:
        super().__init__(
            f"Rede externa bloqueada nos testes: conexão a {destination!r}. "
            "Use um dublê (mock) ou um servidor em loopback."
        )
        self.destination = destination


def allowed_names_from_environment(environ: Mapping[str, str]) -> frozenset[str]:
    """Hosts nomeados pela configuração do ambiente, além de localhost."""
    database_host = environ.get("DATABASE_HOST", "").strip() or DEFAULT_DATABASE_HOST
    qdrant_url = environ.get("QDRANT_URL", "").strip() or DEFAULT_QDRANT_URL
    names = {"localhost", database_host.lower()}
    qdrant_host = urlsplit(qdrant_url).hostname
    if qdrant_host:
        names.add(qdrant_host.lower())
    return frozenset(names)


def _canonical_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return None


def is_allowed_destination(
    host: str,
    *,
    allowed_names: frozenset[str],
    allowed_ips: frozenset[str] | set[str],
) -> bool:
    """Loopback, hosts configurados e os IPs que esses hosts resolveram são permitidos."""
    normalized = host.lower()
    if normalized in allowed_names or normalized in _LOOPBACK_NAMES:
        return True
    address = _canonical_ip(normalized)
    if address is None:
        return False
    return address.is_loopback or str(address) in allowed_ips


_lock = threading.Lock()
_allowed_names: frozenset[str] = allowed_names_from_environment({})
_allowed_ips: set[str] = set()
_blocked: list[str] = []

_original_getaddrinfo = socket.getaddrinfo
_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex


def _refuse(destination: str) -> None:
    with _lock:
        _blocked.append(destination)
    raise ExternalNetworkBlocked(destination)


def _is_allowed(host: str) -> bool:
    with _lock:
        names, ips = _allowed_names, frozenset(_allowed_ips)
    return is_allowed_destination(host, allowed_names=names, allowed_ips=ips)


def _guarded_getaddrinfo(host, port, *args, **kwargs):
    name = host.decode() if isinstance(host, bytes) else host
    if not name or _is_allowed(name):
        results = _original_getaddrinfo(host, port, *args, **kwargs)
        if name and name.lower() in _allowed_names:
            with _lock:
                for result in results:
                    address = _canonical_ip(result[4][0])
                    if address is not None:
                        _allowed_ips.add(str(address))
        return results
    _refuse(name)


def _check_connect(sock: socket.socket, address) -> None:
    if sock.family == socket.AF_UNIX or not isinstance(address, tuple):
        return
    host = address[0]
    name = host.decode() if isinstance(host, bytes) else host
    if not _is_allowed(name):
        _refuse(name)


def _guarded_connect(self, address):
    _check_connect(self, address)
    return _original_connect(self, address)


def _guarded_connect_ex(self, address):
    _check_connect(self, address)
    return _original_connect_ex(self, address)


def install(environ: Mapping[str, str] | None = None) -> None:
    """Liga o bloqueio para todo o processo, inclusive threads."""
    global _allowed_names
    with _lock:
        _allowed_names = allowed_names_from_environment(os.environ if environ is None else environ)
        _allowed_ips.clear()
    socket.getaddrinfo = _guarded_getaddrinfo
    socket.socket.connect = _guarded_connect
    socket.socket.connect_ex = _guarded_connect_ex


def take_blocked_attempts() -> list[str]:
    """Devolve os destinos bloqueados desde a última chamada e zera o registro."""
    with _lock:
        taken = list(_blocked)
        _blocked.clear()
    return taken
