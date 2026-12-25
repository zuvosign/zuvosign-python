"""Against a real ZuvoSign API in test mode. Skipped unless these are set:

    ZUVOSIGN_TEST_BASE_URL   e.g. http://127.0.0.1:4000
    ZUVOSIGN_TEST_KEY        a test key (zs_test_...) with the read, files, write, send and webhooks scopes
    ZUVOSIGN_TEST_PDF        a path to a PDF (one page or more)
"""

from __future__ import annotations

import io
import json
import os
import uuid
from typing import Iterator

import pytest

from zuvosign import InvalidRequestError, ZuvoSign
from zuvosign.cli import main as cli_main

BASE = os.environ.get("ZUVOSIGN_TEST_BASE_URL")
KEY = os.environ.get("ZUVOSIGN_TEST_KEY")
PDF = os.environ.get("ZUVOSIGN_TEST_PDF")

pytestmark = pytest.mark.skipif(not (BASE and KEY), reason="set ZUVOSIGN_TEST_BASE_URL and ZUVOSIGN_TEST_KEY to run against a real API")

SIGNER = {"name": "Lena Ortiz", "email": "lena.ortiz+sign@example.com"}


@pytest.fixture(scope="module")
def client() -> Iterator[ZuvoSign]:
    with ZuvoSign(KEY, base_url=BASE) as c:
        yield c


@pytest.fixture(scope="module")
def pdf() -> str:
    if not PDF or not os.path.isfile(PDF):
        pytest.skip("set ZUVOSIGN_TEST_PDF to a PDF file")
    return PDF


def test_usage(client: ZuvoSign) -> None:
    u = client.usage.get()
    assert u["object"] == "usage" and u["mode"] == "test"


def test_envelope_lifecycle(client: ZuvoSign, pdf: str) -> None:
    key = "sdk-py-" + uuid.uuid4().hex
    env = client.envelopes.create(
        title="Supplier agreement (SDK check)",
        recipients=[SIGNER],
        fields=[{"recipient": 0, "type": "signature", "page": 1, "x": 72, "y": 96, "width": 180, "height": 44}],
        send=False,
        files=[pdf],
        idempotency_key=key,
    )
    try:
        assert env["object"] == "envelope" and env["status"] == "draft" and env["mode"] == "test"
        assert env["documents"][0]["page_count"] >= 1 and len(env["fields"]) == 1
        assert client.last_response is not None and not client.last_response.idempotent_replayed

        again = client.envelopes.create(
            title="Supplier agreement (SDK check)",
            recipients=[SIGNER],
            fields=[{"recipient": 0, "type": "signature", "page": 1, "x": 72, "y": 96, "width": 180, "height": 44}],
            send=False,
            files=[pdf],
            idempotency_key=key,
        )
        assert again["id"] == env["id"]
        assert client.last_response is not None and client.last_response.headers.get("Idempotent-Replayed") == "true"

        got = client.envelopes.get(env["id"])
        assert got["recipients"][0]["email"] == SIGNER["email"]
        assert any(e["id"] == env["id"] for e in client.envelopes.list_all(status="draft"))

        updated = client.envelopes.update(env["id"], title="Supplier agreement 2027 (SDK check)")
        assert updated["title"] == "Supplier agreement 2027 (SDK check)"

        original = client.envelopes.download(env["id"], file="original")
        assert bytes(original).startswith(b"%PDF")
    finally:
        client.envelopes.delete(env["id"])


def test_missing_id(client: ZuvoSign) -> None:
    with pytest.raises(InvalidRequestError) as e:
        client.envelopes.get("env_" + "0" * 32)
    assert e.value.code == "resource_missing" and e.value.status == 404
    assert e.value.request_id and e.value.request_id.startswith("req_")


def test_events_feed(client: ZuvoSign) -> None:
    # A page where the feed is open for the account, the events_feed_off error where it is not.
    try:
        page = client.events.list(after=0, limit=1)
        assert page["object"] == "list"
    except InvalidRequestError as e:
        assert e.code == "events_feed_off" and e.status == 404
        assert str(e).startswith("[404] The events feed is not open")
        assert e.request_id and e.request_id.startswith("req_")


def test_verify(client: ZuvoSign, pdf: str) -> None:
    out = client.verify(pdf)
    assert out["object"] == "verification"


def test_webhook_endpoints(client: ZuvoSign) -> None:
    try:
        ep = client.webhook_endpoints.create(url="https://hooks.example.com/zuvosign", events=["envelope.completed"])
    except InvalidRequestError as e:
        # The API resolves the host before it accepts an address; hooks.example.com has no DNS record, so fall back
        # to example.com itself, which resolves to a public address.
        assert e.code == "webhook_url_refused" and e.param == "url"
        ep = client.webhook_endpoints.create(url="https://example.com/zuvosign", events=["envelope.completed"])
    try:
        assert ep.get("secret", "").startswith("whsec_")
        assert any(x["id"] == ep["id"] for x in client.webhook_endpoints.list()["data"])
    finally:
        assert client.webhook_endpoints.delete(ep["id"])["id"] == ep["id"]


def test_test_mail(client: ZuvoSign) -> None:
    assert isinstance(client.test_mode.mail(limit=5)["data"], list)


def test_cli_send_draft(client: ZuvoSign, pdf: str) -> None:
    out, err = io.StringIO(), io.StringIO()
    code = cli_main(
        ["send", pdf, "--to", "Omar Haddad <omar.haddad+sign@example.com>", "--to", "mia.chen+sign@example.com", "--draft", "--json"],
        env={"ZUVOSIGN_API_KEY": KEY or "", "ZUVOSIGN_BASE_URL": BASE or ""},
        stdout=out,
        stderr=err,
    )
    assert code == 0, err.getvalue()
    env = json.loads(out.getvalue())
    try:
        assert env["status"] == "draft"
        assert sorted(f["type"] for f in env["fields"]) == ["date", "date", "signature", "signature"]
        last = env["documents"][0]["page_count"]
        assert all(f["page"] == last for f in env["fields"])
    finally:
        client.envelopes.delete(env["id"])
