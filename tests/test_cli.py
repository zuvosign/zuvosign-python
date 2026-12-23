from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from typing import Any, Dict, List, Tuple

import pytest
from conftest import fake_key
from mock_server import Mock, error, parse_multipart

import zuvosign
from zuvosign.cli import main, parse_person, signer_fields

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(mock: Mock, *argv: str, env: Any = None) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    e = {"ZUVOSIGN_API_KEY": fake_key(), "ZUVOSIGN_BASE_URL": mock.base} if env is None else env
    code = main(list(argv), env=e, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def bodies(mock: Mock) -> List[Dict[str, Any]]:
    return [r for r in mock.requests]


def test_parse_person() -> None:
    assert parse_person("Lena Ortiz <lena.ortiz@example.com>") == ("Lena Ortiz", "lena.ortiz@example.com")
    assert parse_person('"Omar Haddad" <omar@example.com>') == ("Omar Haddad", "omar@example.com")
    assert parse_person("mia.chen@example.com") == ("mia.chen", "mia.chen@example.com")


def test_signer_fields_layout() -> None:
    f = signer_fields([612, 792], 3, ["rcp_a", "rcp_b", "rcp_c"])
    sigs = [x for x in f if x["type"] == "signature"]
    dates = [x for x in f if x["type"] == "date"]
    assert len(sigs) == 3 and len(dates) == 3
    assert all(x["page"] == 3 and x["document"] == 0 for x in f)
    assert all(x["width"] == 180 and x["height"] == 44 for x in sigs)
    # two to a row: a and b share a row, c is below them
    assert sigs[0]["y"] == sigs[1]["y"] > sigs[2]["y"]
    assert sigs[0]["x"] < sigs[1]["x"] and sigs[2]["x"] == sigs[0]["x"]
    for s, d in zip(sigs, dates):
        assert d["x"] == s["x"] and d["y"] + d["height"] <= s["y"]
    for x in f:
        assert x["x"] + x["width"] <= 612 - 36 + 0.01


def test_signer_fields_narrow_page_one_column() -> None:
    f = signer_fields([300, 500], 1, ["rcp_a", "rcp_b"])
    sigs = [x for x in f if x["type"] == "signature"]
    assert sigs[0]["x"] == sigs[1]["x"] and sigs[0]["y"] > sigs[1]["y"]


def test_send(mock: Mock, pdf_file: str) -> None:
    code, out, err = run(mock, "send", pdf_file, "--to", "Lena Ortiz <lena.ortiz+sign@example.com>", "--to", "omar.haddad+sign@example.com", "--message", "Please sign by Friday.")
    assert code == 0, err
    assert out.startswith("Sent env_") and '"supplier-agreement"' in out and "Lena Ortiz" in out
    create, fields, send = mock.requests
    assert (create["method"], create["path"]) == ("POST", "/v1/envelopes")
    data, files = parse_multipart(create["headers"]["content-type"], create["body"])
    body = json.loads(data or "{}")
    assert body["title"] == "supplier-agreement" and body["message"] == "Please sign by Friday."
    assert [r["name"] for r in body["recipients"]] == ["Lena Ortiz", "omar.haddad+sign"]
    assert [f[0] for f in files] == ["file"]
    assert (fields["method"], fields["path"].endswith("/fields")) == ("PUT", True)
    placed = json.loads(fields["body"])["fields"]
    assert [p["type"] for p in placed] == ["signature", "date", "signature", "date"]
    assert all(p["page"] == 2 for p in placed)  # the mock's documents have 2 pages
    assert placed[2]["x"] > placed[0]["x"]  # last page is 595 wide: two to a row
    assert send["path"].endswith("/send")


def test_send_draft_json(mock: Mock, pdf_file: str) -> None:
    code, out, _ = run(mock, "send", pdf_file, "--to", "mia.chen@example.com", "--title", "NDA", "--draft", "--json")
    assert code == 0
    env = json.loads(out)
    assert env["status"] == "draft" and env["title"] == "NDA" and len(env["fields"]) == 2
    assert not any(r["path"].endswith("/send") for r in mock.requests)


def test_status_list_whoami(mock: Mock, pdf_file: str) -> None:
    run(mock, "send", pdf_file, "--to", "lena.ortiz@example.com", "--draft")
    env_id = mock.requests[0]["headers"] and json.loads(run(mock, "list", "--json")[1])["data"][0]["id"]
    code, out, _ = run(mock, "status", env_id)
    assert code == 0 and out.startswith(env_id) and "draft" in out and "lena.ortiz@example.com" in out
    code, out, _ = run(mock, "list", "--status", "draft", "--limit", "5")
    assert code == 0 and env_id in out
    assert mock.requests[-1]["query"] == {"limit": "5", "status": "draft"}
    code, out, _ = run(mock, "whoami")
    assert code == 0 and "Key mode: test" in out and "Documents: 3 of 100" in out


def test_status_missing_is_exit_1(mock: Mock) -> None:
    code, _, err = run(mock, "status", "env_" + "9" * 32)
    assert code == 1 and "[404] No envelope has that id." in err and "request req_mock" in err


def test_verify(mock: Mock, pdf_file: str) -> None:
    code, out, _ = run(mock, "verify", pdf_file)
    assert code == 0 and out.strip() == "supplier-agreement.pdf: not_signed"
    code, out, _ = run(mock, "verify", pdf_file, "--json")
    assert json.loads(out)["object"] == "verification"


def test_download(mock: Mock, pdf_file: str, tmp_path: Any) -> None:
    run(mock, "send", pdf_file, "--to", "lena.ortiz@example.com")
    env_id = json.loads(run(mock, "list", "--json")[1])["data"][0]["id"]
    target = tmp_path / "signed.pdf"
    code, out, _ = run(mock, "download", env_id, "--out", str(target))
    assert code == 0 and target.read_bytes().startswith(b"%PDF") and "Saved" in out
    code, _, err = run(mock, "download", env_id, "--out", str(target))
    assert code == 2 and "already exists" in err
    code, _, _ = run(mock, "download", env_id, "--out", str(target), "--force", "--file", "original")
    assert code == 0


def test_usage_errors_exit_2(mock: Mock, pdf_file: str) -> None:
    assert run(mock, "send", pdf_file)[0] == 2  # --to missing
    assert run(mock, "send", pdf_file, "--to", "not an email")[0] == 2
    assert run(mock, "send", "missing.pdf", "--to", "a@example.com")[0] == 2
    assert run(mock, "list", "--limit", "500")[0] == 2
    assert run(mock, "frobnicate")[0] == 2
    assert run(mock)[0] == 2
    assert mock.requests == []


def test_key_only_from_env(mock: Mock) -> None:
    code, _, err = run(mock, "whoami", env={"ZUVOSIGN_BASE_URL": mock.base})
    assert code == 2 and "No API key" in err
    code, _, err = run(mock, "whoami", env={"ZUVOSIGN_KEY": "invented_live_key_abcdefghijkl", "ZUVOSIGN_BASE_URL": mock.base})
    assert code == 2 and "zs_test_" in err
    assert run(mock, "whoami", "--api-key", fake_key())[0] == 2  # there is no such flag


def test_http_base_url_refused(mock: Mock) -> None:
    code, _, err = run(mock, "whoami", env={"ZUVOSIGN_API_KEY": fake_key(), "ZUVOSIGN_BASE_URL": "http://api.zuvosign.com"})
    assert code == 2 and "https" in err


def test_api_error_exit_1(mock: Mock) -> None:
    mock.force("GET /v1/usage", 401, error(401, "api_key_revoked", "The key was revoked."))
    code, _, err = run(mock, "whoami")
    assert code == 1 and "[401] The key was revoked." in err


def test_version_and_help() -> None:
    env = {**os.environ, "PYTHONPATH": os.path.join(ROOT, "src")}
    env.pop("ZUVOSIGN_API_KEY", None)
    r = subprocess.run([sys.executable, "-m", "zuvosign", "--version"], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip() == f"zuvosign {zuvosign.__version__}"
    r = subprocess.run([sys.executable, "-m", "zuvosign", "--help"], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0 and "send" in r.stdout and "ZUVOSIGN_API_KEY" in r.stdout
    r = subprocess.run([sys.executable, "-m", "zuvosign", "send", "--help"], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0 and "--draft" in r.stdout


@pytest.mark.parametrize("cmd", ["status", "download"])
def test_needs_an_id(mock: Mock, cmd: str) -> None:
    assert run(mock, cmd)[0] == 2
