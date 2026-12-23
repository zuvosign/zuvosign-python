from __future__ import annotations

import io
import json
import os
from email.utils import formatdate
from typing import Any, List

import httpx
import pytest
from conftest import fake_key
from mock_server import Mock, error, parse_multipart

import zuvosign
from zuvosign import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    ConfigurationError,
    EVENTS_FEED_OFF,
    IdempotencyError,
    InvalidRequestError,
    PermissionDeniedError,
    PlanLimitError,
    RateLimitError,
    ServerError,
    ZuvoSign,
    ZuvoSignError,
)

# ------------------------------------------------------------------ options


def test_key_from_argument_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    k = fake_key()
    assert ZuvoSign(k).api_key_mode == "test"
    monkeypatch.setenv("ZUVOSIGN_KEY", fake_key("live"))
    assert ZuvoSign().api_key_mode == "live"
    monkeypatch.setenv("ZUVOSIGN_API_KEY", k)
    c = ZuvoSign()
    assert c.api_key_mode == "test"  # ZUVOSIGN_API_KEY comes first
    assert k not in repr(c)


def test_missing_key_is_refused_before_any_request() -> None:
    with pytest.raises(ConfigurationError) as e:
        ZuvoSign()
    assert e.value.code == "missing_api_key"


@pytest.mark.parametrize("bad", ["sk_test_123456789", "zs_oat_123456789012", "zs_test", "zs_test_ab cd ef gh", "Bearer zs_test_x"])
def test_key_prefix_refused(bad: str) -> None:
    with pytest.raises(ConfigurationError) as e:
        ZuvoSign(bad)
    assert e.value.code == "invalid_api_key"


@pytest.mark.parametrize("url", ["http://api.zuvosign.com", "http://192.168.1.5:3000", "ftp://localhost", "https://", "https://u:p@api.zuvosign.com"])
def test_base_url_must_be_https(url: str) -> None:
    with pytest.raises(ConfigurationError) as e:
        ZuvoSign(fake_key(), base_url=url)
    assert e.value.code == "invalid_base_url"


@pytest.mark.parametrize("url", ["http://localhost:4000", "http://127.0.0.1:4000/", "http://[::1]:4000", "https://api.zuvosign.com"])
def test_base_url_allowed(url: str) -> None:
    assert ZuvoSign(fake_key(), base_url=url).base_url == url.rstrip("/")


def test_base_url_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ZUVOSIGN_BASE_URL", "http://localhost:9999")
    assert ZuvoSign(fake_key()).base_url == "http://localhost:9999"
    assert ZuvoSign(fake_key()).base_url != zuvosign.DEFAULT_BASE_URL


# ------------------------------------------------------------------ headers


def test_headers_on_a_read(client: ZuvoSign, mock: Mock) -> None:
    client.usage.get()
    h = mock.requests[-1]["headers"]
    assert h["authorization"].startswith("Bearer zs_test_")
    assert h["accept"] == "application/json"
    assert h["user-agent"] == f"zuvosign-python/{zuvosign.__version__}"
    assert "idempotency-key" not in h
    assert "zuvosign-version" not in h


def test_api_version_header(mock: Mock) -> None:
    c = ZuvoSign(fake_key(), base_url=mock.base, api_version="2026-12-17")
    c.usage.get()
    assert mock.requests[-1]["headers"]["zuvosign-version"] == "2026-12-17"


def test_every_write_gets_an_idempotency_key(client: ZuvoSign, mock: Mock) -> None:
    e = client.envelopes.create(title="Lease renewal")
    client.envelopes.update(e["id"], title="Lease renewal 2027")
    client.envelopes.delete(e["id"])
    keys = [r["headers"].get("idempotency-key") for r in mock.requests]
    assert all(k and k.startswith("zs-sdk-") for k in keys)
    assert len(set(keys)) == 3


def test_callers_own_idempotency_key_and_replay(client: ZuvoSign, mock: Mock) -> None:
    a = client.envelopes.create(title="Office lease", idempotency_key="lease-2026-0001")
    assert client.last_response is not None and not client.last_response.idempotent_replayed
    b = client.envelopes.create(title="Office lease", idempotency_key="lease-2026-0001")
    assert a["id"] == b["id"]
    assert client.last_response is not None
    assert client.last_response.headers["Idempotent-Replayed"] == "true"
    assert client.last_response.idempotent_replayed
    assert [r["headers"]["idempotency-key"] for r in mock.requests] == ["lease-2026-0001"] * 2


def test_idempotency_key_checked(client: ZuvoSign) -> None:
    with pytest.raises(ConfigurationError):
        client.envelopes.create(title="x", idempotency_key="has space")
    with pytest.raises(ConfigurationError):
        client.envelopes.create(title="x", idempotency_key="k" * 256)


def test_last_response(client: ZuvoSign) -> None:
    assert client.last_response is None
    client.usage.get()
    lr = client.last_response
    assert lr is not None and lr.status == 200 and lr.request_id and lr.request_id.startswith("req_")


# ------------------------------------------------------------------ retries


def test_retry_429_honours_retry_after_seconds(client: ZuvoSign, mock: Mock, sleeps: List[float]) -> None:
    mock.force("POST /v1/envelopes", 429, error(429, "rate_limited", "Too many requests."), {"Retry-After": "7"}, times=2)
    e = client.envelopes.create(title="Retry check")
    assert e["object"] == "envelope"
    assert sleeps == [7.0, 7.0]
    keys = {r["headers"]["idempotency-key"] for r in mock.requests}
    assert len(mock.requests) == 3 and len(keys) == 1  # the same key on every try


def test_retry_503_honours_retry_after_http_date(client: ZuvoSign, mock: Mock, sleeps: List[float]) -> None:
    import time

    when = formatdate(time.time() + 20, usegmt=True)
    mock.force("GET /v1/usage", 503, error(503, "sending_paused", "Paused."), {"Retry-After": when})
    client.usage.get()
    assert len(sleeps) == 1 and 15 <= sleeps[0] <= 21


def test_backoff_without_retry_after(client: ZuvoSign, mock: Mock, sleeps: List[float]) -> None:
    mock.force("GET /v1/usage", 500, error(500, "server_error", "On our side."), times=3)
    client.usage.get()
    assert len(sleeps) == 3
    for i, s in enumerate(sleeps):
        base = 0.5 * 2**i
        assert base * 0.75 <= s <= base


def test_retries_run_out(client: ZuvoSign, mock: Mock, sleeps: List[float]) -> None:
    mock.force("GET /v1/usage", 502, "<html>Bad gateway</html>", times=10)
    with pytest.raises(ServerError) as e:
        client.usage.get()
    assert len(sleeps) == 3 and len(mock.requests) == 4
    assert e.value.code == "http_502"


def test_max_retries_zero(mock: Mock, sleeps: List[float]) -> None:
    c = ZuvoSign(fake_key(), base_url=mock.base, max_retries=0, sleep=sleeps.append)
    mock.force("GET /v1/usage", 429, error(429, "rate_limited", "Slow down."), {"Retry-After": "1"})
    with pytest.raises(RateLimitError) as e:
        c.usage.get()
    assert e.value.retry_after == 1.0 and sleeps == []


def test_wait_over_120_seconds_is_not_slept(client: ZuvoSign, mock: Mock, sleeps: List[float]) -> None:
    mock.force("GET /v1/usage", 429, error(429, "too_many_failed_keys", "Wait 15 minutes."), {"Retry-After": "900"})
    with pytest.raises(RateLimitError) as e:
        client.usage.get()
    assert sleeps == [] and e.value.retry_after == 900.0 and e.value.code == "too_many_failed_keys"


def test_polled_too_often_waits_for_retry_after(client: ZuvoSign, mock: Mock, sleeps: List[float]) -> None:
    e = client.envelopes.create(title="Poll check")
    mock.force("GET /v1/envelopes/", 429, error(429, "envelope_polled_too_often", "Use webhooks."), {"Retry-After": "12"})
    assert client.envelopes.get(e["id"])["id"] == e["id"]
    assert sleeps == [12.0]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 413, 415, 422])
def test_no_retry_on_4xx(client: ZuvoSign, mock: Mock, sleeps: List[float], status: int) -> None:
    mock.force("GET /v1/usage", status, error(status, "parameter_invalid", "Wrong."), {"Retry-After": "1"}, times=5)
    with pytest.raises(APIError):
        client.usage.get()
    assert sleeps == [] and len(mock.requests) == 1


def _flaky_transport(fail: int, exc: Exception) -> Any:
    calls: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) <= fail:
            raise exc
        return httpx.Response(201, json={"id": "env_" + "a" * 32, "object": "envelope"}, headers={"Request-Id": "req_x"})

    return httpx.MockTransport(handler), calls


def test_network_errors_retry_with_the_same_key(sleeps: List[float]) -> None:
    t, calls = _flaky_transport(2, httpx.ConnectError("refused"))
    c = ZuvoSign(fake_key(), base_url="https://api.zuvosign.com", transport=t, sleep=sleeps.append)
    assert c.envelopes.create(title="Network check")["object"] == "envelope"
    assert len(calls) == 3 and len(sleeps) == 2
    assert len({r.headers["Idempotency-Key"] for r in calls}) == 1


def test_network_error_final(sleeps: List[float]) -> None:
    t, _ = _flaky_transport(99, httpx.ConnectError("refused"))
    c = ZuvoSign(fake_key(), base_url="https://api.zuvosign.com", transport=t, sleep=sleeps.append, max_retries=1)
    with pytest.raises(APIConnectionError) as e:
        c.usage.get()
    assert not isinstance(e.value, APITimeoutError)


def test_timeout_error(sleeps: List[float]) -> None:
    t, _ = _flaky_transport(99, httpx.ReadTimeout("slow"))
    c = ZuvoSign(fake_key(), base_url="https://api.zuvosign.com", transport=t, sleep=sleeps.append, max_retries=2)
    with pytest.raises(APITimeoutError):
        c.usage.get()
    assert len(sleeps) == 2


def test_redirects_are_not_followed() -> None:
    seen: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(302, headers={"Location": "https://elsewhere.example.com/steal"})

    c = ZuvoSign(fake_key(), base_url="https://api.zuvosign.com", transport=httpx.MockTransport(handler))
    with pytest.raises(APIError):
        c.usage.get()
    assert len(seen) == 1


# ------------------------------------------------------------------ errors


ERROR_CASES = [
    (400, "parameter_invalid", InvalidRequestError),
    (404, "resource_missing", InvalidRequestError),
    (409, "not_open", InvalidRequestError),
    (413, "file_too_large", InvalidRequestError),
    (415, "unsupported_content_type", InvalidRequestError),
    (422, "pdf_unreadable", InvalidRequestError),
    (401, "invalid_api_key", AuthenticationError),
    (403, "missing_scope", PermissionDeniedError),
    (403, "monthly_document_limit", PlanLimitError),
    (402, "balance_empty", PlanLimitError),
    (429, "rate_limited", RateLimitError),
    (409, "idempotency_key_reused", IdempotencyError),
    (400, "idempotency_key_invalid", IdempotencyError),
    (500, "server_error", ServerError),
    (503, "webhooks_paused", ServerError),
]


@pytest.mark.parametrize("status,code,cls", ERROR_CASES)
def test_error_classes(mock: Mock, status: int, code: str, cls: type, sleeps: List[float]) -> None:
    body = error(status, code, "Something is off.", "title", rid="req_abc123")
    if code == "monthly_document_limit":
        body["error"]["type"] = "plan_limit_error"
    if code == "balance_empty":
        body["error"]["type"] = "invalid_request_error"  # what the API sends today for 402
    c = ZuvoSign(fake_key(), base_url=mock.base, max_retries=0, sleep=sleeps.append)
    mock.force("GET /v1/usage", status, body)
    with pytest.raises(cls) as e:
        c.usage.get()
    err = e.value
    assert isinstance(err, APIError) and isinstance(err, ZuvoSignError)
    assert err.status == status and err.code == code
    assert str(err) == f"[{status}] Something is off." and err.message == str(err)
    assert err.param == "title" and err.request_id == "req_abc123"
    assert err.doc_url and err.doc_url.endswith("#" + code)
    assert err.body == body


def test_missing_object(client: ZuvoSign) -> None:
    with pytest.raises(InvalidRequestError) as e:
        client.envelopes.get("env_" + "0" * 32)
    assert e.value.code == "resource_missing" and e.value.status == 404
    assert str(e.value) == "[404] No envelope has that id."


def test_non_json_error_page(client: ZuvoSign, mock: Mock) -> None:
    mock.force("GET /v1/usage", 403, "<html><body>Blocked by a proxy</body></html>")
    with pytest.raises(PermissionDeniedError) as e:
        client.usage.get()
    assert e.value.code == "http_403" and str(e.value).startswith("[403] ")
    assert e.value.request_id and e.value.request_id.startswith("req_")  # from the Request-Id header
    assert "Blocked" in str(e.value.body)


def test_unknown_error_type_falls_back_on_status(client: ZuvoSign, mock: Mock) -> None:
    mock.force("GET /v1/usage", 418, {"error": {"type": "teapot_error", "code": "teapot", "message": "Short and stout."}})
    with pytest.raises(InvalidRequestError):
        client.usage.get()


# ------------------------------------------------------------------ files


def test_multipart_shape(client: ZuvoSign, mock: Mock, pdf_file: str) -> None:
    client.envelopes.create(
        title="Supplier agreement",
        recipients=[{"name": "Lena Ortiz", "email": "lena.ortiz+sign@example.com"}],
        files=[pdf_file, b"%PDF-1.4 bytes", ("annex.pdf", io.BytesIO(b"%PDF annex")), io.BytesIO(b"%PDF stream")],
    )
    r = mock.requests[-1]
    assert r["headers"]["content-type"].startswith("multipart/form-data; boundary=zuvosign-")
    data, files = parse_multipart(r["headers"]["content-type"], r["body"])
    assert data is not None and json.loads(data) == {"title": "Supplier agreement", "recipients": [{"name": "Lena Ortiz", "email": "lena.ortiz+sign@example.com"}]}
    assert [f[0] for f in files] == ["file"] * 4
    assert [f[1] for f in files] == ["supplier-agreement.pdf", "document.pdf", "annex.pdf", "document.pdf"]
    assert files[2][2] == b"%PDF annex"


def test_named_binary_file_object(client: ZuvoSign, mock: Mock, pdf_file: str) -> None:
    with open(pdf_file, "rb") as f:
        client.envelopes.create(title="From an open file", files=[f])
    _, files = parse_multipart(mock.requests[-1]["headers"]["content-type"], mock.requests[-1]["body"])
    assert files[0][1] == "supplier-agreement.pdf"


def test_text_file_object_refused(client: ZuvoSign, pdf_file: str) -> None:
    with open(pdf_file, "r", encoding="latin-1") as f:
        with pytest.raises(ConfigurationError):
            client.envelopes.create(title="x", files=[f])


def test_more_than_ten_files_refused(client: ZuvoSign, mock: Mock) -> None:
    with pytest.raises(ConfigurationError) as e:
        client.envelopes.create(title="x", files=[b"%PDF"] * 11)
    assert e.value.code == "too_many_files" and mock.requests == []


def test_file_over_50_mb_refused(client: ZuvoSign, mock: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    import zuvosign._files as f

    monkeypatch.setattr(f, "MAX_FILE_BYTES", 10)
    with pytest.raises(ConfigurationError) as e:
        client.envelopes.create(title="x", files=[b"%PDF-1.7 more than ten"])
    assert e.value.code == "file_too_large" and mock.requests == []


def test_missing_path_refused(client: ZuvoSign) -> None:
    with pytest.raises(ConfigurationError):
        client.verify(os.path.join("no", "such", "file.pdf"))


def test_verify_sends_one_file(client: ZuvoSign, mock: Mock, pdf_file: str) -> None:
    out = client.verify(pdf_file)
    assert out["object"] == "verification"
    _, files = parse_multipart(mock.requests[-1]["headers"]["content-type"], mock.requests[-1]["body"])
    assert len(files) == 1 and files[0][0] == "file"


def test_json_documents_without_files(client: ZuvoSign, mock: Mock) -> None:
    client.envelopes.create({"title": "Base64 route", "documents": [{"file_name": "a.pdf", "content_base64": "JVBERi0="}]})
    r = mock.requests[-1]
    assert r["headers"]["content-type"] == "application/json"
    assert json.loads(r["body"])["documents"][0]["file_name"] == "a.pdf"


def test_params_and_kwargs_merge(client: ZuvoSign, mock: Mock) -> None:
    client.envelopes.create({"title": "From params", "message": "Hello"}, title="From kwargs")
    assert json.loads(mock.requests[-1]["body"]) == {"title": "From kwargs", "message": "Hello"}


# ------------------------------------------------------------------ pages and downloads


def test_list_all_follows_cursors(client: ZuvoSign, mock: Mock) -> None:
    made = [client.envelopes.create(title=f"Order {i}")["id"] for i in range(7)]
    mock.requests.clear()
    seen = [e["id"] for e in client.envelopes.list_all(limit=3)]
    assert seen == list(reversed(made))
    assert [r["query"].get("cursor") is None for r in mock.requests] == [True, False, False]


def test_list_all_with_status_filter(client: ZuvoSign) -> None:
    client.envelopes.create(title="Draft one")
    client.envelopes.create(title="Sent one", send=True)
    assert [e["title"] for e in client.envelopes.list_all(status="sent")] == ["Sent one"]


def test_generic_paginate(client: ZuvoSign) -> None:
    for i in range(4):
        client.envelopes.create(title=f"P{i}")
    assert len(list(client.paginate(client.envelopes.list, limit=1))) == 4


def test_events_after_and_next_after(client: ZuvoSign, mock: Mock) -> None:
    seqs = [e["sequence"] for e in client.events.list_all(after=1, limit=2)]
    assert seqs == [2, 3, 4, 5]
    assert [r["query"]["after"] for r in mock.requests] == ["1", "3"]
    page = client.events.list(after=5)
    assert page["data"] == [] and page["next_after"] == 5


def test_events_feed_not_open_is_a_clear_error(client: ZuvoSign, mock: Mock) -> None:
    for code, message in (("not_found", "There is nothing at this path."), ("resource_missing", "There is nothing at this path."), ("route_not_found", "There is no GET /v1/events. See the reference.")):
        mock.force("GET /v1/events", 404, error(404, code, message), times=2)
        with pytest.raises(InvalidRequestError) as caught:
            client.events.list(after=0)
        assert caught.value.status == 404 and caught.value.code == "events_feed_off"
        assert str(caught.value) == f"[404] {EVENTS_FEED_OFF}"
        assert caught.value.request_id == "req_mock"
        with pytest.raises(InvalidRequestError) as caught2:
            list(client.events.list_all())
        assert caught2.value.code == "events_feed_off"
    # Any other error on the feed is passed on unchanged.
    mock.force("GET /v1/events", 401, error(401, "api_key_revoked", "The key was revoked."))
    with pytest.raises(AuthenticationError) as caught3:
        client.events.list()
    assert caught3.value.code == "api_key_revoked"


def test_download_and_save(client: ZuvoSign, tmp_path: Any) -> None:
    e = client.envelopes.create(title="Download check")
    data = client.envelopes.download(e["id"], file="original")
    assert data.startswith(b"%PDF") and data.file_name == "original.pdf" and data.content_type == "application/pdf"
    target = tmp_path / "out.pdf"
    data.save_to(str(target))
    assert target.read_bytes() == bytes(data)
    with pytest.raises(ConfigurationError):
        data.save_to(str(target))
    data.save_to(str(target), overwrite=True)
    assert data.save_to(str(tmp_path), overwrite=True).endswith("original.pdf")


def test_download_sends_any_accept(client: ZuvoSign, mock: Mock) -> None:
    e = client.envelopes.create(title="Zip")
    z = client.envelopes.download(e["id"], file="zip")
    assert mock.requests[-1]["headers"]["accept"] == "*/*" and mock.requests[-1]["query"] == {"file": "zip"}
    assert z.content_type == "application/zip"


def test_set_fields_and_send(client: ZuvoSign, mock: Mock) -> None:
    e = client.envelopes.create(title="Fields", recipients=[{"name": "Omar Haddad", "email": "omar.haddad@example.com"}])
    rid = e["recipients"][0]["id"]
    e2 = client.envelopes.set_fields(e["id"], [{"recipient_id": rid, "type": "signature", "page": 1, "x": 72, "y": 72}])
    assert mock.requests[-1]["method"] == "PUT" and e2["fields"][0]["recipient_id"] == rid
    assert client.envelopes.send(e["id"])["status"] == "sent"
    assert mock.requests[-1]["body"] == b""


def test_path_ids_are_escaped(client: ZuvoSign, mock: Mock) -> None:
    with pytest.raises(InvalidRequestError):
        client.envelopes.get("../usage")
    assert mock.requests[-1]["path"] == "/v1/envelopes/..%2Fusage"


def test_empty_id_refused(client: ZuvoSign, mock: Mock) -> None:
    with pytest.raises(ConfigurationError):
        client.envelopes.get("")
    assert mock.requests == []


def test_generic_request(client: ZuvoSign, mock: Mock) -> None:
    out = client.request("POST", "/v1/webhook-endpoints", body={"url": "https://hooks.example.com/zuvosign", "events": ["envelope.completed"]})
    assert out["secret"].startswith("whsec_")
    assert mock.requests[-1]["headers"]["idempotency-key"].startswith("zs-sdk-")
    page = client.request("GET", "/v1/envelopes", query={"limit": 5, "status": None})
    assert page["object"] == "list" and mock.requests[-1]["query"] == {"limit": "5"}


def test_context_manager(mock: Mock) -> None:
    with ZuvoSign(fake_key(), base_url=mock.base) as c:
        assert c.usage.get()["object"] == "usage"
