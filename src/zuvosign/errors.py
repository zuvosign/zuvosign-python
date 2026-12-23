"""Every error the SDK raises.

    ZuvoSignError
      APIError                    the API answered with an error
        InvalidRequestError       400, 404, 409 (not idempotency), 413, 415, 422
        AuthenticationError       401
        PermissionDeniedError     403
        PlanLimitError            403 for a plan limit, and 402
        RateLimitError            429
        IdempotencyError          an Idempotency-Key problem
        ServerError               5xx
      APIConnectionError          no answer at all
        APITimeoutError           no answer in time
      SignatureVerificationError  a webhook signature did not match
      ConfigurationError          a wrong key, base URL or argument, found before any request
"""

from __future__ import annotations

import json
from typing import Any, Dict, Mapping, Optional, Type

__all__ = [
    "ZuvoSignError",
    "APIError",
    "InvalidRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
    "PlanLimitError",
    "RateLimitError",
    "IdempotencyError",
    "ServerError",
    "APIConnectionError",
    "APITimeoutError",
    "SignatureVerificationError",
    "ConfigurationError",
    "error_from_response",
]


class ZuvoSignError(Exception):
    """The base of every error from this package."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        type: Optional[str] = None,
        code: Optional[str] = None,
        param: Optional[str] = None,
        request_id: Optional[str] = None,
        doc_url: Optional[str] = None,
        retry_after: Optional[float] = None,
        body: Any = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.type = type
        self.code = code
        self.param = param
        self.request_id = request_id
        self.doc_url = doc_url
        self.retry_after = retry_after
        self.body = body
        self.headers: Dict[str, str] = dict(headers or {})

    def __str__(self) -> str:
        return self.message

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(status={self.status!r}, code={self.code!r}, message={self.message!r}, request_id={self.request_id!r})"


class APIError(ZuvoSignError):
    """The API answered, and the answer is an error. `status` and `code` say which."""


class InvalidRequestError(APIError):
    """The request is wrong (400, 404, 409, 413, 415, 422). `param` names the field when there is one."""


class AuthenticationError(APIError):
    """The key is missing, unknown, revoked or expired (401)."""


class PermissionDeniedError(APIError):
    """The key or the account may not do this (403)."""


class PlanLimitError(APIError):
    """A plan limit is reached, or the balance cannot pay (403 or 402)."""


class RateLimitError(APIError):
    """Too many requests (429). `retry_after` holds the seconds to wait."""


class IdempotencyError(APIError):
    """The Idempotency-Key is not valid, still in use, or was used with another request."""


class ServerError(APIError):
    """A failure on the API's side (5xx). Retrying with the same Idempotency-Key is safe."""


class APIConnectionError(ZuvoSignError):
    """The request got no answer (network down, DNS, connection refused or reset)."""


class APITimeoutError(APIConnectionError):
    """The request got no answer in time."""


class SignatureVerificationError(ZuvoSignError):
    """A webhook request's ZuvoSign-Signature header does not match its body, or is too old."""


class ConfigurationError(ZuvoSignError):
    """The client cannot make the request as asked: a wrong key, base URL or argument."""


_BY_TYPE: Dict[str, Type[APIError]] = {
    "invalid_request_error": InvalidRequestError,
    "authentication_error": AuthenticationError,
    "permission_error": PermissionDeniedError,
    "plan_limit_error": PlanLimitError,
    "rate_limit_error": RateLimitError,
    "idempotency_error": IdempotencyError,
}

_TYPE_BY_STATUS: Dict[int, str] = {
    400: "invalid_request_error",
    401: "authentication_error",
    402: "plan_limit_error",
    403: "permission_error",
    404: "invalid_request_error",
    409: "invalid_request_error",
    413: "invalid_request_error",
    415: "invalid_request_error",
    422: "invalid_request_error",
    429: "rate_limit_error",
}


def _class_for(status: int, err_type: Optional[str], code: Optional[str]) -> Type[APIError]:
    if status == 402:
        return PlanLimitError
    if code and code.startswith("idempotency_"):
        return IdempotencyError
    if err_type in _BY_TYPE:
        return _BY_TYPE[err_type]
    if status >= 500:
        return ServerError
    fallback = _TYPE_BY_STATUS.get(status)
    if fallback:
        return _BY_TYPE[fallback]
    if 400 <= status < 500:
        return InvalidRequestError
    return APIError


def error_from_response(
    status: int,
    content: bytes,
    headers: Optional[Mapping[str, str]] = None,
    retry_after: Optional[float] = None,
) -> APIError:
    """One error from an answer: the API's error shape when it is there, else a plain error with code http_<status>."""
    hdrs = {k.lower(): v for k, v in (headers or {}).items()}
    body: Any = None
    try:
        body = json.loads(content.decode("utf-8")) if content else None
    except (ValueError, UnicodeDecodeError):
        body = None
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict) and isinstance(err.get("code"), str) and isinstance(err.get("message"), str):
        code: str = err["code"]
        err_type = err.get("type") if isinstance(err.get("type"), str) else None
        message = err["message"]
        param = err.get("param") if isinstance(err.get("param"), str) else None
        request_id = err.get("request_id") if isinstance(err.get("request_id"), str) else None
        doc_url = err.get("doc_url") if isinstance(err.get("doc_url"), str) else None
    else:
        code = f"http_{status}"
        err_type = _TYPE_BY_STATUS.get(status, "api_error")
        kind = (hdrs.get("content-type") or "").split(";")[0].strip() or "no content type"
        message = f"The API answered with HTTP {status} and a body that is not its error shape ({kind})."
        param = None
        request_id = None
        doc_url = None
        if body is None and content:
            body = content.decode("utf-8", "replace")[:2000]
    request_id = request_id or hdrs.get("request-id")
    cls = _class_for(status, err_type, code)
    return cls(
        f"[{status}] {message}",
        status=status,
        type=err_type,
        code=code,
        param=param,
        request_id=request_id,
        doc_url=doc_url,
        retry_after=retry_after,
        body=body,
        headers=hdrs,
    )


EVENTS_FEED_OFF = "The events feed is not open for your account yet. Webhooks still deliver every event. Write to ZuvoSign to have the feed opened."


def events_feed_error(e: APIError) -> APIError:
    """While the events feed is not open for an account the API answers 404 as if the path did not exist.

    That bare 404 becomes an InvalidRequestError with the code events_feed_off and a message that says what it means.
    Any other error is given back unchanged.
    """
    if e.status == 404 and e.code in ("not_found", "resource_missing", "route_not_found"):
        return InvalidRequestError(
            f"[404] {EVENTS_FEED_OFF}",
            status=404,
            type="invalid_request_error",
            code="events_feed_off",
            param=None,
            request_id=e.request_id,
            doc_url=e.doc_url,
            body=e.body,
            headers=e.headers,
        )
    return e
