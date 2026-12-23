from __future__ import annotations

import json
import time

import pytest

from zuvosign import SignatureVerificationError, webhooks

SECRET = "whsec_" + "ab12" * 8
OTHER = "whsec_" + "cd34" * 8
EVENT = {"id": "evt_" + "e" * 32, "object": "event", "sequence": 9, "type": "envelope.completed", "created": "2026-12-20T10:00:00.000Z", "mode": "test", "api_version": "2026-12-17", "data": {"envelope": {"id": "env_" + "1" * 32, "status": "completed", "external_id": "PO-1182"}}}
BODY = json.dumps(EVENT, separators=(",", ":"))


def test_good_signature_bytes_and_str() -> None:
    now = int(time.time())
    header = webhooks.sign(BODY, SECRET, now)
    assert webhooks.verify(BODY.encode(), header, SECRET)["type"] == "envelope.completed"
    assert webhooks.verify(BODY, header, SECRET)["id"] == EVENT["id"]
    assert webhooks.verify(bytearray(BODY.encode()), header, SECRET)["sequence"] == 9


def test_signature_matches_the_api_formula() -> None:
    import hashlib
    import hmac

    t = 1766224800
    want = hmac.new(SECRET.encode(), f"{t}.{BODY}".encode(), hashlib.sha256).hexdigest()
    assert webhooks.sign(BODY, SECRET, t) == f"t={t},v1={want}"


def test_tampered_body() -> None:
    header = webhooks.sign(BODY, SECRET)
    with pytest.raises(SignatureVerificationError) as e:
        webhooks.verify(BODY.replace("completed", "declined"), header, SECRET)
    assert e.value.code == "signature_mismatch"


def test_wrong_secret() -> None:
    with pytest.raises(SignatureVerificationError):
        webhooks.verify(BODY, webhooks.sign(BODY, OTHER), SECRET)


def test_old_and_future_times() -> None:
    now = time.time()
    old = webhooks.sign(BODY, SECRET, int(now) - 301)
    with pytest.raises(SignatureVerificationError) as e:
        webhooks.verify(BODY, old, SECRET, now=now)
    assert e.value.code == "signature_too_old"
    with pytest.raises(SignatureVerificationError):
        webhooks.verify(BODY, webhooks.sign(BODY, SECRET, int(now) + 400), SECRET, now=now)
    assert webhooks.verify(BODY, old, SECRET, tolerance=600, now=now)["object"] == "event"


def test_rolled_secret_two_v1() -> None:
    t = int(time.time())
    old_v1 = webhooks.sign(BODY, OTHER, t).split("v1=")[1]
    new_v1 = webhooks.sign(BODY, SECRET, t).split("v1=")[1]
    header = f"t={t},v1={old_v1},v1={new_v1}"
    assert webhooks.verify(BODY, header, SECRET)["type"] == "envelope.completed"
    assert webhooks.verify(BODY, header, OTHER)["type"] == "envelope.completed"
    assert webhooks.verify(BODY, webhooks.sign(BODY, OTHER, t), [SECRET, OTHER])["object"] == "event"
    with pytest.raises(SignatureVerificationError):
        webhooks.verify(BODY, header, "whsec_" + "00" * 16)


@pytest.mark.parametrize("header", [None, "", "garbage", "t=abc,v1=00", "t=123", "v1=00", "t=1,v1=é"])
def test_bad_headers(header: str) -> None:
    with pytest.raises(SignatureVerificationError):
        webhooks.verify(BODY, header, SECRET)


def test_parsed_json_body_refused() -> None:
    with pytest.raises(SignatureVerificationError):
        webhooks.verify(EVENT, webhooks.sign(BODY, SECRET), SECRET)  # type: ignore[arg-type]


def test_no_secret() -> None:
    with pytest.raises(SignatureVerificationError):
        webhooks.verify(BODY, webhooks.sign(BODY, SECRET), "")


def test_parse_header_spaces() -> None:
    assert webhooks.parse_header(" t=5 , v1=AB ,v1=cd") == (5, ["ab", "cd"])
