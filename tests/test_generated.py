from __future__ import annotations

import ast
import os
import subprocess
import sys

from zuvosign._operations import OPERATIONS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_generated_files_are_fresh() -> None:
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "generate.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_every_operation_has_a_method() -> None:
    src = open(os.path.join(ROOT, "src", "zuvosign", "resources.py"), encoding="utf-8").read()
    src += open(os.path.join(ROOT, "src", "zuvosign", "_client.py"), encoding="utf-8").read()
    used = {n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert sorted(set(OPERATIONS) - used) == []


def test_operation_table_shape() -> None:
    assert OPERATIONS["getEnvelopes"].cursor_param == "cursor"
    assert OPERATIONS["getEvents"].next_field == "next_after"
    assert OPERATIONS["postEnvelopes"].multipart and OPERATIONS["postVerify"].multipart
    assert OPERATIONS["getEnvelopesByIdDownload"].binary
    assert all(op.path.startswith("/v1/") for op in OPERATIONS.values())


def test_types_import_on_this_python() -> None:
    from zuvosign import types

    assert "envelope.completed" in types.WEBHOOK_EVENT_TYPES
    assert "resource_missing" in types.ERROR_CODES
