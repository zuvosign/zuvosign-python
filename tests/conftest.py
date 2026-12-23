from __future__ import annotations

import os
import secrets
import sys
from typing import Any, Iterator, List

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from mock_server import Mock  # noqa: E402

from zuvosign import ZuvoSign  # noqa: E402


def fake_key(mode: str = "test") -> str:
    return f"zs_{mode}_" + secrets.token_hex(16)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("ZUVOSIGN_API_KEY", "ZUVOSIGN_KEY", "ZUVOSIGN_BASE_URL"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture(scope="session")
def _server() -> Iterator[Mock]:
    m = Mock()
    yield m
    m.close()


@pytest.fixture
def mock(_server: Mock) -> Mock:
    _server.reset()
    return _server


@pytest.fixture
def sleeps() -> List[float]:
    return []


@pytest.fixture
def client(mock: Mock, sleeps: List[float]) -> Iterator[ZuvoSign]:
    c = ZuvoSign(fake_key(), base_url=mock.base, sleep=sleeps.append)
    yield c
    c.close()


@pytest.fixture
def pdf_file(tmp_path: Any) -> str:
    p = tmp_path / "supplier-agreement.pdf"
    p.write_bytes(b"%PDF-1.7\n% invented test file\n%%EOF\n")
    return str(p)
