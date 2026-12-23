"""Files given to the SDK: a path, bytes, a binary file object, or a (name, data) tuple."""

from __future__ import annotations

import base64
import os
import uuid
from typing import IO, Any, List, Optional, Sequence, Tuple, Union

from .errors import ConfigurationError

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_FILES = 10
DEFAULT_NAME = "document.pdf"

#: What a file can be: a path (str or PathLike), bytes, a binary file object, or (name, data).
FileInput = Union[
    str,
    "os.PathLike[str]",
    bytes,
    bytearray,
    memoryview,
    IO[bytes],
    Tuple[str, Union[bytes, bytearray, memoryview, IO[bytes], str, "os.PathLike[str]"]],
]

_TYPES = {
    ".pdf": "application/pdf",
    ".p7m": "application/pkcs7-mime",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


class LoadedFile:
    """One file read into memory, ready to send."""

    __slots__ = ("name", "data")

    def __init__(self, name: str, data: bytes) -> None:
        self.name = name
        self.data = data

    @property
    def content_type(self) -> str:
        return _TYPES.get(os.path.splitext(self.name)[1].lower(), "application/octet-stream")

    def base64(self) -> str:
        return base64.b64encode(self.data).decode("ascii")


def _read(value: Any, name: Optional[str]) -> LoadedFile:
    if isinstance(value, (str, os.PathLike)):
        path = os.fspath(value)
        if not isinstance(path, str):
            raise ConfigurationError("A file path must be text.", code="invalid_file")
        if not os.path.isfile(path):
            raise ConfigurationError(f"No file at {path!r}.", code="invalid_file")
        size = os.path.getsize(path)
        _check_size(size, name or os.path.basename(path))
        with open(path, "rb") as f:
            return LoadedFile(name or os.path.basename(path) or DEFAULT_NAME, f.read())
    if isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
        _check_size(len(data), name or DEFAULT_NAME)
        return LoadedFile(name or DEFAULT_NAME, data)
    read = getattr(value, "read", None)
    if callable(read):
        data = read()
        if isinstance(data, str):
            raise ConfigurationError("Open the file in binary mode (\"rb\"): the SDK sends bytes.", code="invalid_file")
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise ConfigurationError("The file object's read() did not give bytes.", code="invalid_file")
        data = bytes(data)
        own = getattr(value, "name", None)
        guess = os.path.basename(own) if isinstance(own, str) and own and not own.startswith("<") else None
        final = name or guess or DEFAULT_NAME
        _check_size(len(data), final)
        return LoadedFile(final, data)
    raise ConfigurationError(
        "A file must be a path, bytes, a binary file object, or a (name, data) tuple.", code="invalid_file"
    )


def _check_size(size: int, name: str) -> None:
    if size > MAX_FILE_BYTES:
        raise ConfigurationError(
            f"{name} is {size / 1024 / 1024:.1f} MB; the API takes files of at most 50 MB.", code="file_too_large", param="file"
        )


def load_file(value: Any) -> LoadedFile:
    """Read one file input into memory."""
    if isinstance(value, tuple):
        if len(value) != 2 or not isinstance(value[0], str):
            raise ConfigurationError("A file tuple is (name, data).", code="invalid_file")
        return _read(value[1], value[0] or None)
    return _read(value, None)


def load_files(values: Union[Sequence[Any], Any]) -> List[LoadedFile]:
    """Read every file; one file alone is taken as a list of one."""
    if values is None:
        return []
    if isinstance(values, (list,)) or (isinstance(values, Sequence) and not isinstance(values, (str, bytes, bytearray, memoryview, tuple))):
        items = list(values)
    else:
        items = [values]
    if len(items) > MAX_FILES:
        raise ConfigurationError(f"At most {MAX_FILES} files go in one request; {len(items)} were given.", code="too_many_files", param="file")
    return [load_file(v) for v in items]


class Multipart:
    """A multipart/form-data body: the JSON in a part named "data", each file in a part named "file"."""

    def __init__(self, data_json: Optional[str], files: Sequence[LoadedFile]) -> None:
        self.boundary = "zuvosign-" + uuid.uuid4().hex
        parts: List[bytes] = []
        if data_json is not None:
            parts.append(
                f'--{self.boundary}\r\nContent-Disposition: form-data; name="data"\r\n\r\n'.encode("utf-8")
                + data_json.encode("utf-8")
                + b"\r\n"
            )
        for f in files:
            safe = "".join(c for c in f.name if c not in '"\r\n\\') or DEFAULT_NAME
            head = (
                f'--{self.boundary}\r\nContent-Disposition: form-data; name="file"; filename="{safe}"\r\n'
                f"Content-Type: {f.content_type}\r\n\r\n"
            )
            parts.append(head.encode("utf-8") + f.data + b"\r\n")
        parts.append(f"--{self.boundary}--\r\n".encode("utf-8"))
        self.body = b"".join(parts)

    @property
    def content_type(self) -> str:
        return f"multipart/form-data; boundary={self.boundary}"
