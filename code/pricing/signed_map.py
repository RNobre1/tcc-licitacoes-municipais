"""Check that a signed PDF is one issued version of the quotation map with a signature on top.

A signing program never touches the bytes it signs: it appends the signature to the file. So the
signed file has to start with the issued one, and the signature has to carry the digest of what
is there. Who signed, whether the certificate is valid and what else was added to the file are not
checked here: the page and the document send the reader to validar.iti.gov.br for that.
"""

from __future__ import annotations

import hashlib
import itertools
import re

_RANGE_RE = re.compile(rb"/ByteRange\s*\[\s*(\d{1,10})\s+(\d{1,10})\s+(\d{1,10})\s+(\d{1,10})\s*\]")
# A process has one or two signatures; the ceiling keeps a forged file from holding the server.
_MOST_SIGNATURES = 20
_ALGORITHMS = ("sha256", "sha512", "sha384", "sha1")

NO_FILE = "Escolha o PDF assinado antes de enviar."
NOT_A_PDF = "O arquivo não é um PDF."
ANOTHER_FILE = (
    "O arquivo não é esta versão do mapa com uma assinatura. Baixe o PDF desta versão, assine e "
    "envie o arquivo que o programa gravou, sem imprimir nem converter."
)
NOT_SIGNED = "Este PDF ainda não tem assinatura digital."
BROKEN = (
    "A assinatura não corresponde ao conteúdo do arquivo. Baixe o PDF desta versão e assine "
    "de novo."
)


class SignedMapRefused(Exception):
    """The file is not the issued map signed; the message is the reason, for the page."""


def _covers(signed: bytes, issued_size: int, numbers: tuple[int, ...]) -> bool:
    """Whether one signature covers the whole issued file and carries the digest of its range."""
    start, head_size, tail_start, tail_size = numbers
    tail_end = tail_start + tail_size
    if start != 0 or not issued_size <= head_size < tail_start <= tail_end <= len(signed):
        return False
    try:
        envelope = bytes.fromhex(signed[head_size:tail_start].strip(b"<> \r\n\t").decode("ascii"))
    except ValueError:
        return False
    content = signed[:head_size] + signed[tail_start:tail_end]
    return any(hashlib.new(name, content).digest() in envelope for name in _ALGORITHMS)


def check_signed_map(signed: bytes, issued: bytes) -> None:
    """Refuse, with the reason, anything but the issued file with a signature that fits it."""
    if not signed.startswith(b"%PDF-"):
        raise SignedMapRefused(NOT_A_PDF)
    if not signed.startswith(issued):
        raise SignedMapRefused(ANOTHER_FILE)
    found = itertools.islice(_RANGE_RE.finditer(signed, len(issued)), _MOST_SIGNATURES)
    signatures = [tuple(map(int, match.groups())) for match in found]
    if not signatures:
        raise SignedMapRefused(NOT_SIGNED)
    if not any(_covers(signed, len(issued), numbers) for numbers in signatures):
        raise SignedMapRefused(BROKEN)
