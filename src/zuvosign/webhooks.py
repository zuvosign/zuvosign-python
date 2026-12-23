"""Check the ZuvoSign-Signature header of a webhook request before you trust its body.

    from zuvosign import webhooks
    event = webhooks.verify(raw_body, request.headers["ZuvoSign-Signature"], secret)

The header is t=<unix seconds>,v1=<hex HMAC-SHA256 of "t.body" with the endpoint's secret>. While a secret rolls,
it carries one v1 per secret; any one that matches is enough.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, List, Optional, Tuple, Union, cast

from .errors import SignatureVerificationError
from .types import WebhookEvent

__all__ = ["verify", "sign", "parse_header", "SIGNATURE_HEADER", "DEFAULT_TOLERANCE"]

SIGNATURE_HEADER = "ZuvoSign-Signature"
DEFAULT_TOLERANCE = 300

Body = Union[bytes, bytearray, memoryview, str]


def _bytes(body: Body) -> bytes:
    if isinstance(body, str):
        return body.encode("utf-8")
    if isinstance(body, (bytes, bytearray, memoryview)):
        return bytes(body)
    raise SignatureVerificationError(
        "The body must be the raw bytes or text as received, not parsed JSON.", code="invalid_body"
    )


def parse_header(header: Optional[str]) -> Tuple[int, List[str]]:
    """(t, [every v1]) from a ZuvoSign-Signature header."""
    if not header or not isinstance(header, str):
        raise SignatureVerificationError("The ZuvoSign-Signature header is missing.", code="missing_signature")
    t: Optional[int] = None
    v1: List[str] = []
    for part in header.split(","):
        k, sep, v = part.strip().partition("=")
        if not sep:
            continue
        k = k.strip()
        v = v.strip()
        if k == "t":
            try:
                t = int(v)
            except ValueError:
                raise SignatureVerificationError("The signature's time is not a number.", code="invalid_signature") from None
        elif k == "v1" and v and v.isascii():
            v1.append(v.lower())
    if t is None or not v1:
        raise SignatureVerificationError(
            "The ZuvoSign-Signature header has no t=... or no v1=... part.", code="invalid_signature"
        )
    return t, v1


def _mac(secret: str, t: int, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), f"{t}.".encode("ascii") + body, hashlib.sha256).hexdigest()


def sign(body: Body, secret: str, t: Optional[int] = None) -> str:
    """A ZuvoSign-Signature header for a body, for your tests."""
    ts = int(time.time()) if t is None else int(t)
    return f"t={ts},v1={_mac(secret, ts, _bytes(body))}"


def verify(
    raw_body: Body,
    header: Optional[str],
    secret: Union[str, List[str]],
    tolerance: int = DEFAULT_TOLERANCE,
    now: Optional[float] = None,
) -> WebhookEvent:
    """The event, when the header matches the body and is fresh. Raises SignatureVerificationError otherwise.

    secret can be a list (the old and the new secret while you switch). tolerance is in seconds; 0 turns the time
    check off (not advised).
    """
    secrets = [secret] if isinstance(secret, str) else list(secret)
    secrets = [s for s in secrets if s]
    if not secrets:
        raise SignatureVerificationError("No webhook secret given (it starts with whsec_).", code="missing_secret")
    body = _bytes(raw_body)
    t, given = parse_header(header)
    current = time.time() if now is None else now
    if tolerance and abs(current - t) > tolerance:
        raise SignatureVerificationError(
            f"The signature is {abs(current - t):.0f} seconds away from now; at most {tolerance} is accepted.",
            code="signature_too_old",
        )
    matched = False
    for s in secrets:
        want = _mac(s, t, body)
        for v in given:
            # Every comparison runs, in constant time, so timing tells nothing.
            if hmac.compare_digest(want, v):
                matched = True
    if not matched:
        raise SignatureVerificationError("No signature in the header matches the body.", code="signature_mismatch")
    try:
        event: Any = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise SignatureVerificationError("The signed body is not JSON.", code="invalid_body") from None
    return cast(WebhookEvent, event)
