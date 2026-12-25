"""The two clients: ZuvoSign (sync, httpx.Client) and AsyncZuvoSign (async, httpx.AsyncClient)."""

from __future__ import annotations

import asyncio
import time
from types import TracebackType
from typing import Any, AsyncIterator, Awaitable, Callable, Iterator, Mapping, Optional, Tuple, Type, cast

import httpx

from ._http import DEFAULT_MAX_RETRIES, DEFAULT_TIMEOUT, Core, LastResponse, Prepared, Query, pages_cursor, path_with
from ._operations import OPERATIONS
from .errors import ConfigurationError, ZuvoSignError
from .resources import (
    AsyncBrand,
    AsyncContacts,
    AsyncLabels,
    AsyncEnvelopes,
    AsyncEvents,
    AsyncRecipients,
    AsyncTeam,
    AsyncTemplates,
    AsyncTestMode,
    AsyncUsage,
    AsyncWebhookEndpoints,
    Brand,
    Contacts,
    Labels,
    Envelopes,
    Events,
    Recipients,
    Team,
    Templates,
    TestMode,
    Usage,
    WebhookEndpoints,
)
from .types import VerifyResponse

__all__ = ["ZuvoSign", "AsyncZuvoSign"]


def _cursor_names(page: Mapping[str, Any]) -> Optional[Tuple[str, str]]:
    if "next_after" in page:
        return ("after", "next_after")
    if "next_cursor" in page:
        return ("cursor", "next_cursor")
    return None


class _Base:
    _core: Core

    @property
    def api_key_mode(self) -> str:
        """test or live, from the key's prefix."""
        return self._core.mode

    @property
    def base_url(self) -> str:
        return self._core.base_url

    @property
    def last_response(self) -> Optional[LastResponse]:
        """The raw answer of the last call (status, headers, request_id), or None before the first."""
        return self._core.last_response

    def _prepare(
        self,
        op_id: str,
        path_params: Optional[Mapping[str, Any]],
        query: Optional[Query],
        body: Any,
        files: Optional[Any],
        idempotency_key: Optional[str],
    ) -> Prepared:
        op = OPERATIONS[op_id]
        return self._core.prepare(
            op.method,
            path_with(op.path, path_params or {}),
            query=query,
            body=body,
            files=files,
            idempotency_key=idempotency_key,
            binary=op.binary,
        )

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(base_url={self._core.base_url!r}, mode={self._core.mode!r})"


class ZuvoSign(_Base):
    """The ZuvoSign API client.

        from zuvosign import ZuvoSign
        client = ZuvoSign()  # the key from ZUVOSIGN_API_KEY
        envelope = client.envelopes.get("env_...")
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout: float = DEFAULT_TIMEOUT,
        api_version: Optional[str] = None,
        transport: Optional[httpx.BaseTransport] = None,
        http_client: Optional[httpx.Client] = None,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> None:
        if transport is not None and http_client is not None:
            raise ConfigurationError("Pass transport or http_client, not both.", code="invalid_option")
        self._core = Core(
            api_key=api_key,
            base_url=base_url,
            max_retries=max_retries,
            timeout=timeout,
            api_version=api_version,
            sleep=sleep or time.sleep,
        )
        self._own_client = http_client is None
        self._http = http_client or httpx.Client(transport=transport, timeout=self._core.timeout, follow_redirects=False)
        self.envelopes = Envelopes(self)
        self.recipients = Recipients(self)
        self.templates = Templates(self)
        self.events = Events(self)
        self.webhook_endpoints = WebhookEndpoints(self)
        self.test_mode = TestMode(self)
        self.usage = Usage(self)
        self.team = Team(self)
        self.contacts = Contacts(self)
        self.brand = Brand(self)
        self.labels = Labels(self)

    # ----------------------------------------------------------------- lifecycle
    def close(self) -> None:
        if self._own_client:
            self._http.close()

    def __enter__(self) -> "ZuvoSign":
        return self

    def __exit__(self, exc_type: Optional[Type[BaseException]], exc: Optional[BaseException], tb: Optional[TracebackType]) -> None:
        self.close()

    # ----------------------------------------------------------------- sending
    def _send(self, prep: Prepared) -> Any:
        core = self._core
        attempt = 0
        while True:
            err: ZuvoSignError
            try:
                res = self._http.request(prep.method, prep.url, headers=prep.headers, content=prep.content, timeout=core.timeout)
            except httpx.TransportError as e:
                err = core.transport_error(e)
            else:
                core.record(prep, res)
                if res.is_success:
                    return core.result(prep, res)
                err = core.error(res)
            delay = core.delay_for(err, attempt)
            if delay is None:
                raise err
            cast(Callable[[float], None], core.sleep)(delay)
            attempt += 1

    def _call(
        self,
        op_id: str,
        path_params: Optional[Mapping[str, Any]] = None,
        *,
        query: Optional[Query] = None,
        body: Any = None,
        files: Optional[Any] = None,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        return self._send(self._prepare(op_id, path_params, query, body, files, idempotency_key))

    def request(
        self,
        method: str,
        path: str,
        *,
        query: Optional[Query] = None,
        body: Any = None,
        files: Optional[Any] = None,
        idempotency_key: Optional[str] = None,
        binary: bool = False,
    ) -> Any:
        """Any call by method and path, for a route this version does not name yet.

        client.request("GET", "/v1/envelopes", query={"limit": 5})
        """
        return self._send(
            self._core.prepare(method, path, query=query, body=body, files=files, idempotency_key=idempotency_key, binary=binary)
        )

    def paginate(self, fn: Callable[..., Any], *args: Any, **params: Any) -> Iterator[Any]:
        """Every item of a list method, page by page: for e in client.paginate(client.envelopes.list, status="sent")."""
        while True:
            page = fn(*args, **params)
            for item in page.get("data") or []:
                yield item
            names = _cursor_names(page)
            if names is None:
                return
            go, nxt = pages_cursor(page, names[0], names[1], params.get(names[0]))
            if not go:
                return
            params = {**params, names[0]: nxt}

    def verify(self, file: Any, *, idempotency_key: Optional[str] = None) -> VerifyResponse:
        """Check a signed PDF or .p7m file. file: a path, bytes, a binary file object or (name, data)."""
        return cast(VerifyResponse, self._call("postVerify", files=[file], idempotency_key=idempotency_key))


class AsyncZuvoSign(_Base):
    """The ZuvoSign API client for asyncio.

        async with AsyncZuvoSign() as client:
            envelope = await client.envelopes.get("env_...")
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout: float = DEFAULT_TIMEOUT,
        api_version: Optional[str] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        sleep: Optional[Callable[[float], Awaitable[Any]]] = None,
    ) -> None:
        if transport is not None and http_client is not None:
            raise ConfigurationError("Pass transport or http_client, not both.", code="invalid_option")
        self._core = Core(
            api_key=api_key,
            base_url=base_url,
            max_retries=max_retries,
            timeout=timeout,
            api_version=api_version,
            sleep=sleep or asyncio.sleep,
        )
        self._own_client = http_client is None
        self._http = http_client or httpx.AsyncClient(transport=transport, timeout=self._core.timeout, follow_redirects=False)
        self.envelopes = AsyncEnvelopes(self)
        self.recipients = AsyncRecipients(self)
        self.templates = AsyncTemplates(self)
        self.events = AsyncEvents(self)
        self.webhook_endpoints = AsyncWebhookEndpoints(self)
        self.test_mode = AsyncTestMode(self)
        self.usage = AsyncUsage(self)
        self.team = AsyncTeam(self)
        self.contacts = AsyncContacts(self)
        self.brand = AsyncBrand(self)
        self.labels = AsyncLabels(self)

    async def aclose(self) -> None:
        if self._own_client:
            await self._http.aclose()

    async def __aenter__(self) -> "AsyncZuvoSign":
        return self

    async def __aexit__(self, exc_type: Optional[Type[BaseException]], exc: Optional[BaseException], tb: Optional[TracebackType]) -> None:
        await self.aclose()

    async def _send(self, prep: Prepared) -> Any:
        core = self._core
        attempt = 0
        while True:
            err: ZuvoSignError
            try:
                res = await self._http.request(prep.method, prep.url, headers=prep.headers, content=prep.content, timeout=core.timeout)
            except httpx.TransportError as e:
                err = core.transport_error(e)
            else:
                core.record(prep, res)
                if res.is_success:
                    return core.result(prep, res)
                err = core.error(res)
            delay = core.delay_for(err, attempt)
            if delay is None:
                raise err
            await cast(Callable[[float], Awaitable[Any]], core.sleep)(delay)
            attempt += 1

    async def _call(
        self,
        op_id: str,
        path_params: Optional[Mapping[str, Any]] = None,
        *,
        query: Optional[Query] = None,
        body: Any = None,
        files: Optional[Any] = None,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        return await self._send(self._prepare(op_id, path_params, query, body, files, idempotency_key))

    async def request(
        self,
        method: str,
        path: str,
        *,
        query: Optional[Query] = None,
        body: Any = None,
        files: Optional[Any] = None,
        idempotency_key: Optional[str] = None,
        binary: bool = False,
    ) -> Any:
        """Any call by method and path, for a route this version does not name yet."""
        return await self._send(
            self._core.prepare(method, path, query=query, body=body, files=files, idempotency_key=idempotency_key, binary=binary)
        )

    async def paginate(self, fn: Callable[..., Awaitable[Any]], *args: Any, **params: Any) -> AsyncIterator[Any]:
        """Every item of a list method: async for e in client.paginate(client.envelopes.list, status="sent")."""
        while True:
            page = await fn(*args, **params)
            for item in page.get("data") or []:
                yield item
            names = _cursor_names(page)
            if names is None:
                return
            go, nxt = pages_cursor(page, names[0], names[1], params.get(names[0]))
            if not go:
                return
            params = {**params, names[0]: nxt}

    async def verify(self, file: Any, *, idempotency_key: Optional[str] = None) -> VerifyResponse:
        """Check a signed PDF or .p7m file. file: a path, bytes, a binary file object or (name, data)."""
        return cast(VerifyResponse, await self._call("postVerify", files=[file], idempotency_key=idempotency_key))

