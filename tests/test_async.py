from __future__ import annotations

import asyncio
import json
from typing import Any, List

import httpx
import pytest
from conftest import fake_key
from mock_server import Mock, error, parse_multipart

from zuvosign import APIConnectionError, AsyncZuvoSign, InvalidRequestError, RateLimitError, ServerError


def make(mock: Mock, sleeps: List[float], **kw: Any) -> AsyncZuvoSign:
    async def sleep(s: float) -> None:
        sleeps.append(s)

    return AsyncZuvoSign(fake_key(), base_url=mock.base, sleep=sleep, **kw)


def test_async_create_get_list_all(mock: Mock) -> None:
    async def run() -> None:
        async with make(mock, []) as c:
            ids = [(await c.envelopes.create(title=f"Async {i}"))["id"] for i in range(5)]
            got = await c.envelopes.get(ids[0])
            assert got["title"] == "Async 0"
            seen = [e["id"] async for e in c.envelopes.list_all(limit=2)]
            assert seen == list(reversed(ids))
            seen2 = [e["id"] async for e in c.paginate(c.envelopes.list, limit=3)]
            assert seen2 == seen
            assert c.last_response is not None and c.last_response.status == 200

    asyncio.run(run())


def test_async_retry_same_key_and_retry_after(mock: Mock) -> None:
    sleeps: List[float] = []
    mock.force("POST /v1/envelopes", 503, error(503, "sending_paused", "Paused."), {"Retry-After": "3"})

    async def run() -> None:
        async with make(mock, sleeps) as c:
            await c.envelopes.create(title="Async retry", idempotency_key="order-7781")

    asyncio.run(run())
    assert sleeps == [3.0]
    assert [r["headers"]["idempotency-key"] for r in mock.requests] == ["order-7781", "order-7781"]


def test_async_errors(mock: Mock) -> None:
    sleeps: List[float] = []

    async def run() -> None:
        async with make(mock, sleeps, max_retries=1) as c:
            with pytest.raises(InvalidRequestError) as e:
                await c.envelopes.get("env_" + "1" * 32)
            assert e.value.code == "resource_missing"
            mock.force("GET /v1/usage", 429, error(429, "rate_limited", "Slow."), {"Retry-After": "2"}, times=2)
            with pytest.raises(RateLimitError):
                await c.usage.get()
            mock.force("GET /v1/usage", 400, error(400, "parameter_invalid", "No."))
            with pytest.raises(InvalidRequestError):
                await c.usage.get()

    asyncio.run(run())
    assert sleeps == [2.0]


def test_async_multipart_verify_and_events(mock: Mock, pdf_file: str) -> None:
    async def run() -> None:
        async with make(mock, []) as c:
            v = await c.verify(pdf_file)
            assert v["object"] == "verification"
            _, files = parse_multipart(mock.requests[-1]["headers"]["content-type"], mock.requests[-1]["body"])
            assert files[0][:2] == ("file", "supplier-agreement.pdf")
            seqs = [e["sequence"] async for e in c.events.list_all(limit=2)]
            assert seqs == [1, 2, 3, 4, 5]
            e = await c.envelopes.create(title="Download")
            d = await c.envelopes.download(e["id"])
            assert d.startswith(b"%PDF")
            out = await c.request("GET", "/v1/usage")
            assert out["object"] == "usage"

    asyncio.run(run())


def test_async_network_error_retries() -> None:
    calls: List[httpx.Request] = []
    sleeps: List[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ConnectError("refused")

    async def sleep(s: float) -> None:
        sleeps.append(s)

    async def run() -> None:
        async with AsyncZuvoSign(fake_key(), base_url="https://api.zuvosign.com", transport=httpx.MockTransport(handler), sleep=sleep) as c:
            with pytest.raises(APIConnectionError):
                await c.envelopes.send("env_" + "2" * 32)

    asyncio.run(run())
    assert len(calls) == 4 and len(sleeps) == 3
    assert len({r.headers["Idempotency-Key"] for r in calls}) == 1


def test_async_non_json_5xx(mock: Mock) -> None:
    mock.force("GET /v1/usage", 504, "<html>Gateway timeout</html>", times=9)

    async def run() -> None:
        async with make(mock, [], max_retries=0) as c:
            with pytest.raises(ServerError) as e:
                await c.usage.get()
            assert e.value.code == "http_504"

    asyncio.run(run())
    assert json  # keep import used
