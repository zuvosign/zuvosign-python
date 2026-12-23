"""The parts both clients share: options, request building, retries and answers."""

from __future__ import annotations

import json
import os
import random
import time
import uuid
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union
from urllib.parse import quote, urlsplit

import httpx

from ._files import LoadedFile, Multipart, load_files
from ._version import __version__
from .errors import APIConnectionError, APIError, APITimeoutError, ConfigurationError, ZuvoSignError, error_from_response

DEFAULT_BASE_URL = "https://api.zuvosign.com"
DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_RETRIES = 3
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
BACKOFF_START = 0.5
BACKOFF_CAP = 30.0
JITTER = 0.25
LONGEST_WAIT = 120.0
KEY_PREFIXES = ("zs_test_", "zs_live_")
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
USER_AGENT = f"zuvosign-python/{__version__}"

Query = Mapping[str, Any]


def resolve_api_key(api_key: Optional[str], env: Optional[Mapping[str, str]] = None) -> str:
    """The key from the argument, else ZUVOSIGN_API_KEY, else ZUVOSIGN_KEY. Checked before any request."""
    e = os.environ if env is None else env
    key = api_key if api_key is not None else (e.get("ZUVOSIGN_API_KEY") or e.get("ZUVOSIGN_KEY"))
    if not key:
        raise ConfigurationError(
            "No API key. Pass api_key=..., or set ZUVOSIGN_API_KEY. Make a test key (zs_test_...) under Developers on zuvosign.com.",
            code="missing_api_key",
        )
    key = key.strip()
    if not key.startswith(KEY_PREFIXES):
        raise ConfigurationError(
            "This is not a ZuvoSign API key: a key starts with zs_test_ or zs_live_.", code="invalid_api_key"
        )
    if any(c.isspace() for c in key) or len(key) < 12:
        raise ConfigurationError("The API key looks cut or has spaces in it. Copy it again.", code="invalid_api_key")
    return key


def resolve_base_url(base_url: Optional[str], env: Optional[Mapping[str, str]] = None) -> str:
    """https only, except http for localhost, 127.0.0.1 and [::1], so a key never goes over the network in the clear."""
    e = os.environ if env is None else env
    raw = (base_url or e.get("ZUVOSIGN_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
    u = urlsplit(raw)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ConfigurationError(f"The base URL {raw!r} is not an http(s) URL.", code="invalid_base_url")
    if u.scheme == "http" and u.hostname not in LOCAL_HOSTS:
        raise ConfigurationError(
            "The base URL must start with https:// (http:// only for localhost), so the key is never sent in the clear.",
            code="invalid_base_url",
        )
    if u.query or u.fragment or u.username or u.password:
        raise ConfigurationError("The base URL takes no query, fragment or user name.", code="invalid_base_url")
    return raw


def parse_retry_after(value: Optional[str], now: float) -> Optional[float]:
    """Retry-After as seconds, from a number of seconds or an HTTP date."""
    if not value:
        return None
    v = value.strip()
    try:
        return max(0.0, float(v))
    except ValueError:
        pass
    try:
        at = parsedate_to_datetime(v)
    except (TypeError, ValueError, IndexError):
        return None
    if at is None:
        return None
    return max(0.0, at.timestamp() - now)


def path_with(template: str, params: Mapping[str, Any]) -> str:
    out = template
    for k, v in params.items():
        if v is None or (isinstance(v, str) and not v):
            raise ConfigurationError(f"{k} is required.", code="parameter_missing", param=k)
        out = out.replace("{" + k + "}", quote(str(v), safe=""))
    return out


def clean_query(query: Optional[Query]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in (query or {}).items():
        if v is None:
            continue
        if isinstance(v, bool):
            out[k] = "true" if v else "false"
        else:
            out[k] = str(v)
    return out


class LastResponse:
    """The raw answer of the last call: status, headers and request id."""

    def __init__(self, status: int, headers: httpx.Headers, method: str, url: str) -> None:
        self.status = status
        self.headers = headers
        self.method = method
        self.url = url

    @property
    def request_id(self) -> Optional[str]:
        rid = self.headers.get("request-id")
        return str(rid) if rid is not None else None

    @property
    def idempotent_replayed(self) -> bool:
        return (self.headers.get("idempotent-replayed") or "").lower() == "true"

    def __repr__(self) -> str:
        return f"LastResponse(status={self.status}, request_id={self.request_id!r})"


class DownloadedFile(bytes):
    """The bytes of a download, with the file name the API gave and a save_to helper."""

    file_name: str
    content_type: str

    def __new__(cls, data: bytes, file_name: str = "download", content_type: str = "application/octet-stream") -> "DownloadedFile":
        obj = super().__new__(cls, data)
        obj.file_name = file_name
        obj.content_type = content_type
        return obj

    def save_to(self, path: Union[str, "os.PathLike[str]"], *, overwrite: bool = False) -> str:
        """Write the file. A path that is a folder gets the API's file name. Refuses to replace a file unless overwrite=True."""
        target = os.fspath(path)
        if os.path.isdir(target):
            target = os.path.join(target, self.file_name)
        if os.path.exists(target) and not overwrite:
            raise ConfigurationError(f"{target} already exists. Pass overwrite=True to replace it.", code="file_exists")
        with open(target, "wb") as f:
            f.write(bytes(self))
        return target


def _file_name_of(disposition: Optional[str]) -> Optional[str]:
    if not disposition:
        return None
    for part in disposition.split(";"):
        k, _, v = part.strip().partition("=")
        if k.lower() == "filename" and v:
            name = os.path.basename(v.strip().strip('"'))
            return name or None
    return None


class Prepared:
    """One request, built once and sent the same way on every try."""

    def __init__(self, method: str, url: str, headers: Dict[str, str], content: Optional[bytes], binary: bool) -> None:
        self.method = method
        self.url = url
        self.headers = headers
        self.content = content
        self.binary = binary


class Core:
    """What the sync and async clients share. It never sends anything itself."""

    def __init__(
        self,
        *,
        api_key: Optional[str],
        base_url: Optional[str],
        max_retries: int,
        timeout: float,
        api_version: Optional[str],
        sleep: Optional[Callable[[float], Any]] = None,
        rand: Optional[Callable[[], float]] = None,
        now: Optional[Callable[[], float]] = None,
    ) -> None:
        self.api_key = resolve_api_key(api_key)
        self.base_url = resolve_base_url(base_url)
        if max_retries < 0:
            raise ConfigurationError("max_retries is 0 or more.", code="invalid_option")
        self.max_retries = int(max_retries)
        if timeout <= 0:
            raise ConfigurationError("timeout is a number of seconds above 0.", code="invalid_option")
        self.timeout = float(timeout)
        self.api_version = api_version
        self.rand = rand or random.random
        self.now = now or time.time
        self.sleep = sleep
        self.last_response: Optional[LastResponse] = None

    @property
    def mode(self) -> str:
        return "test" if self.api_key.startswith("zs_test_") else "live"

    # ----------------------------------------------------------------- build
    def prepare(
        self,
        method: str,
        path: str,
        *,
        query: Optional[Query] = None,
        body: Any = None,
        files: Optional[Sequence[Any]] = None,
        idempotency_key: Optional[str] = None,
        binary: bool = False,
    ) -> Prepared:
        method = method.upper()
        if not path.startswith("/"):
            raise ConfigurationError("A path starts with /, for example /v1/envelopes.", code="invalid_path")
        url = self.base_url + path
        q = clean_query(query)
        if q:
            url = str(httpx.URL(url, params=q))
        headers: Dict[str, str] = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "*/*" if binary else "application/json",
            "User-Agent": USER_AGENT,
        }
        if self.api_version:
            headers["ZuvoSign-Version"] = self.api_version
        if method in WRITE_METHODS:
            key = idempotency_key if idempotency_key is not None else f"zs-sdk-{uuid.uuid4()}"
            if not key or len(key) > 255 or any(ord(c) < 0x21 or ord(c) > 0x7E for c in key):
                raise ConfigurationError("idempotency_key is 1 to 255 visible ASCII characters.", code="idempotency_key_invalid")
            headers["Idempotency-Key"] = key
        elif idempotency_key is not None:
            raise ConfigurationError("idempotency_key is only for writes (POST, PUT, PATCH, DELETE).", code="invalid_option")
        content: Optional[bytes] = None
        loaded: List[LoadedFile] = load_files(files) if files is not None else []
        if loaded:
            mp = Multipart(json.dumps(body, separators=(",", ":"), ensure_ascii=False) if body else None, loaded)
            content = mp.body
            headers["Content-Type"] = mp.content_type
        elif body is not None:
            content = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        return Prepared(method, url, headers, content, binary)

    # ----------------------------------------------------------------- answers
    def record(self, prep: Prepared, res: httpx.Response) -> None:
        self.last_response = LastResponse(res.status_code, res.headers, prep.method, prep.url)

    def result(self, prep: Prepared, res: httpx.Response) -> Any:
        if prep.binary:
            ctype = res.headers.get("content-type", "application/octet-stream").split(";")[0].strip()
            return DownloadedFile(res.content, _file_name_of(res.headers.get("content-disposition")) or "download", ctype)
        if not res.content:
            return {}
        try:
            return json.loads(res.content.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            raise APIError(
                f"[{res.status_code}] The API answered with something that is not JSON.",
                status=res.status_code,
                code=f"http_{res.status_code}",
                request_id=res.headers.get("request-id"),
                body=res.content[:2000].decode("utf-8", "replace"),
            ) from e

    def error(self, res: httpx.Response) -> APIError:
        wait = parse_retry_after(res.headers.get("retry-after"), self.now())
        return error_from_response(res.status_code, res.content, dict(res.headers), wait)

    def transport_error(self, exc: Exception) -> ZuvoSignError:
        if isinstance(exc, httpx.TimeoutException):
            err: ZuvoSignError = APITimeoutError(
                f"No answer from {self.base_url} within {self.timeout:g} seconds.", code="timeout"
            )
        else:
            err = APIConnectionError(f"Could not reach {self.base_url}: {exc.__class__.__name__}.", code="connection_error")
        err.__cause__ = exc
        return err

    def backoff(self, attempt: int) -> float:
        """Wait before retry `attempt` (0 first) when there is no Retry-After: 0.5 s doubling, at most 30 s, minus up to 25 percent."""
        base = min(BACKOFF_CAP, BACKOFF_START * (2 ** attempt))
        return base - base * JITTER * self.rand()

    def delay_for(self, err: ZuvoSignError, attempt: int) -> Optional[float]:
        """Seconds to wait before trying again, or None when the error is final."""
        if attempt >= self.max_retries:
            return None
        if isinstance(err, APIConnectionError):
            return self.backoff(attempt)
        if not isinstance(err, APIError) or err.status not in RETRY_STATUSES:
            return None
        wait = err.retry_after if err.retry_after is not None else self.backoff(attempt)
        if wait > LONGEST_WAIT:
            return None
        return wait


def pages_cursor(page: Mapping[str, Any], cursor_param: str, next_field: str, previous: Any) -> Tuple[bool, Any]:
    """(go on?, the next cursor) from one page of a list."""
    nxt = page.get(next_field)
    if not page.get("has_more") or nxt is None or nxt == previous:
        return False, None
    return True, nxt


def _with(*parts: Optional[Mapping[str, Any]], **kwargs: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for p in parts:
        if p:
            out.update(p)
    out.update(kwargs)
    return out


merge = _with
