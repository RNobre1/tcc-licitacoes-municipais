"""PDF files with a digital signature on top, in the shape every signing program leaves them."""

import hashlib

ROOM = 2048


def signed_copy(
    pdf: bytes, *, algorithm: str = "sha256", tampered: bool = False, sign=None
) -> bytes:
    """Append a signature to `pdf`, without touching the bytes that were already there.

    `sign` receives the signed bytes and returns the CMS envelope; without it, the envelope is
    only a DER sequence that carries the digest, which is what the system looks at.
    """
    head = pdf + (
        b"\n900 0 obj\n<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /ETSI.CAdES.detached"
        b" /ByteRange [0 "
    )
    tail = b">\n>>\nendobj\nstartxref\n0\n%%EOF\n"
    # The range has a fixed width, so that filling it does not move the rest.
    start = len(head) + len(b"0000000000 0000000000 0000000000] /Contents ")
    end = start + ROOM + 2
    numbers = f"{start:010d} {end:010d} {len(tail) - 1:010d}".encode()
    body = head + numbers + b"] /Contents <" + b"0" * ROOM + tail
    signed_bytes = body[:start] + body[end:]
    if sign is None:
        digest = hashlib.new(algorithm, signed_bytes).digest()
        envelope = b"\x30\x82" + (len(digest) + 2).to_bytes(2) + b"\x04" + bytes([len(digest)])
        envelope += digest
    else:
        envelope = sign(signed_bytes)
    if tampered:
        envelope = envelope[:-1] + bytes([envelope[-1] ^ 1])
    contents = envelope.hex().encode().ljust(ROOM, b"0")
    return body[: start + 1] + contents + body[end - 1 :]
