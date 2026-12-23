"""The ZuvoSign API for Python: send documents for signature, follow them, download the signed files and verify
signed PDFs.

    from zuvosign import ZuvoSign

    client = ZuvoSign()  # reads ZUVOSIGN_API_KEY
    envelope = client.envelopes.create(
        title="Supplier agreement",
        recipients=[{"name": "Lena Ortiz", "email": "lena.ortiz@example.com"}],
        files=["supplier-agreement.pdf"],
    )
"""

from . import types, webhooks
from ._client import AsyncZuvoSign, ZuvoSign
from ._files import FileInput
from ._http import DEFAULT_BASE_URL, DownloadedFile, LastResponse
from ._version import __version__
from .errors import (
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
    SignatureVerificationError,
    ZuvoSignError,
)

__all__ = [
    "__version__",
    "ZuvoSign",
    "AsyncZuvoSign",
    "DEFAULT_BASE_URL",
    "DownloadedFile",
    "FileInput",
    "LastResponse",
    "types",
    "webhooks",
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
    "EVENTS_FEED_OFF",
]
