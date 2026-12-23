"""The zuvosign command (also python -m zuvosign).

The key comes only from the environment (ZUVOSIGN_API_KEY or ZUVOSIGN_KEY), never from a flag, so it never lands in
your shell history. Exit codes: 0 done, 1 the API refused or could not be reached, 2 a usage error.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, TextIO, Tuple

from ._client import ZuvoSign
from ._http import resolve_api_key, resolve_base_url
from ._version import __version__
from .errors import APIError, ConfigurationError, ZuvoSignError

# The boxes `send` places for each signer at the bottom of the last page (PDF points, from the bottom left).
MARGIN = 36.0
SIGNATURE_W = 180.0
SIGNATURE_H = 44.0
DATE_W = 120.0
DATE_H = 18.0
ROW_H = 76.0
COL_GAP = 24.0
DATE_FIELD_TYPE = "date"  # "Date signed": filled in by itself when the person signs

EPILOG = """examples:
  zuvosign send contract.pdf --to "Lena Ortiz <lena.ortiz@example.com>"
  zuvosign send nda.pdf --to omar.haddad@example.com --to "Mia Chen <mia.chen@example.com>" --draft
  zuvosign status env_0123...
  zuvosign download env_0123... --file signed --out signed.pdf
  zuvosign verify signed.pdf

The key is read from ZUVOSIGN_API_KEY (or ZUVOSIGN_KEY). A test key (zs_test_...) never emails anyone:
use addresses like name+sign@example.com and the person signs by themselves."""


class UsageError(Exception):
    pass


def parse_person(raw: str) -> Tuple[str, str]:
    """'Name <email>' or a bare email; a bare email is named after the part before the @."""
    m = re.match(r"^\s*(.*?)\s*<\s*([^<>\s]+@[^<>\s]+)\s*>\s*$", raw)
    if m:
        name, email = m.group(1).strip().strip('"').strip(), m.group(2)
    else:
        email = raw.strip()
        name = ""
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise UsageError(f'--to {raw!r} is not "Name <email>" or an email address.')
    return (name or email.split("@", 1)[0]), email


def signer_fields(page_size: Sequence[float], page: int, recipient_ids: Sequence[str]) -> List[Dict[str, Any]]:
    """A signature box (180 x 44) and a date for each signer at the bottom of the page, two to a row when they fit."""
    width = float(page_size[0]) if len(page_size) > 0 else 612.0
    height = float(page_size[1]) if len(page_size) > 1 else 792.0
    cols = 2 if width >= 2 * SIGNATURE_W + 2 * MARGIN + COL_GAP else 1
    col_w = (width - 2 * MARGIN) / cols
    rows = math.ceil(len(recipient_ids) / cols)
    if MARGIN + rows * ROW_H > height * 0.6:
        raise UsageError(
            f"{len(recipient_ids)} signers do not fit at the bottom of the last page. Use --draft and place the fields on zuvosign.com."
        )
    out: List[Dict[str, Any]] = []
    for i, rid in enumerate(recipient_ids):
        row_from_top = i // cols
        base = MARGIN + (rows - 1 - row_from_top) * ROW_H
        x = MARGIN + (i % cols) * col_w
        out.append({"recipient_id": rid, "type": "signature", "document": 0, "page": page, "x": x, "y": base + DATE_H + 4, "width": SIGNATURE_W, "height": SIGNATURE_H})
        out.append({"recipient_id": rid, "type": DATE_FIELD_TYPE, "document": 0, "page": page, "x": x, "y": base, "width": DATE_W, "height": DATE_H})
    return out


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="zuvosign",
        description="Send documents for signature, follow them and verify signed PDFs with the ZuvoSign API.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version=f"zuvosign {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>")

    s = sub.add_parser("send", help="send files for signature", epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    s.add_argument("files", nargs="+", metavar="file", help="PDF files (at most 10, 50 MB each)")
    s.add_argument("--to", action="append", required=True, metavar='"Name <email>"', help="a signer; repeat for more")
    s.add_argument("--title", help="the title people see (default: the first file's name)")
    s.add_argument("--message", help="a message shown in the invitation")
    s.add_argument("--draft", action="store_true", help="make the draft with its fields, but do not send it")
    s.add_argument("--json", action="store_true", help="print the envelope as JSON")

    st = sub.add_parser("status", help="show one envelope and its people")
    st.add_argument("id", metavar="env_id")
    st.add_argument("--json", action="store_true")

    ls = sub.add_parser("list", help="list envelopes, newest first")
    ls.add_argument("--status", choices=["draft", "sent", "completed", "declined", "voided", "expired"])
    ls.add_argument("--limit", type=int, default=10, help="how many (1 to 100, default 10)")
    ls.add_argument("--json", action="store_true")

    dl = sub.add_parser("download", help="download a file of an envelope")
    dl.add_argument("id", metavar="env_id")
    dl.add_argument("--file", default="signed", choices=["signed", "original", "audit_trail", "zip"])
    dl.add_argument("--out", help="where to save it (default: the file's own name here)")
    dl.add_argument("--force", action="store_true", help="replace a file that is already there")

    v = sub.add_parser("verify", help="check a signed PDF or .p7m file")
    v.add_argument("file")
    v.add_argument("--json", action="store_true")

    w = sub.add_parser("whoami", help="show the key's mode and this month's use")
    w.add_argument("--json", action="store_true")
    return p


def _client(env: Mapping[str, str]) -> ZuvoSign:
    return ZuvoSign(api_key=resolve_api_key(None, env), base_url=resolve_base_url(None, env))


def _dump(value: Any, out: TextIO) -> None:
    out.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def _people(env_obj: Mapping[str, Any], out: TextIO) -> None:
    for r in env_obj.get("recipients") or []:
        out.write(f"  {r.get('name')} <{r.get('email')}>  {r.get('role')}  {r.get('status')}\n")


def cmd_send(c: ZuvoSign, a: argparse.Namespace, out: TextIO) -> int:
    people = [parse_person(t) for t in a.to]
    if len(a.files) > 10:
        raise UsageError("At most 10 files go in one envelope.")
    for f in a.files:
        if not os.path.isfile(f):
            raise UsageError(f"No file at {f}.")
    title = a.title or os.path.splitext(os.path.basename(a.files[0]))[0][:150] or "Document"
    body: Dict[str, Any] = {"title": title, "recipients": [{"name": n, "email": e, "role": "signer"} for n, e in people]}
    if a.message:
        body["message"] = a.message
    env = c.envelopes.create(files=a.files, **body)
    docs = env.get("documents") or []
    pages = int(docs[0].get("page_count") or 1) if docs else 1
    sizes = (docs[0].get("page_sizes") or []) if docs else []
    last = sizes[-1] if sizes else [612.0, 792.0]
    by_email: Dict[str, str] = {}
    for r in env.get("recipients") or []:
        if r.get("role") == "signer":
            by_email.setdefault(str(r.get("email", "")).lower(), str(r["id"]))
    ids = [by_email[e.lower()] for _, e in people if e.lower() in by_email]
    if len(ids) != len(people):
        raise ZuvoSignError("The answer did not list every signer; the draft is kept. Check it on zuvosign.com.", code="cli_signers")
    env = c.envelopes.set_fields(env["id"], signer_fields(last, pages, ids))  # type: ignore[arg-type]
    if not a.draft:
        env = c.envelopes.send(env["id"])
    if a.json:
        _dump(env, out)
        return 0
    if a.draft:
        out.write(f"Draft {env['id']} \"{env['title']}\" made with {len(ids)} signer(s). Send it with the API or on zuvosign.com.\n")
    else:
        held = " It waits for a quick review before anyone is emailed." if env.get("held") else ""
        out.write(f"Sent {env['id']} \"{env['title']}\" to {len(ids)} signer(s).{held}\n")
    _people(env, out)
    return 0


def cmd_status(c: ZuvoSign, a: argparse.Namespace, out: TextIO) -> int:
    env = c.envelopes.get(a.id)
    if a.json:
        _dump(env, out)
        return 0
    out.write(f"{env['id']}  {env['status']}  \"{env['title']}\"  ({env['mode']} mode)\n")
    if env.get("completed_at"):
        out.write(f"  completed {env['completed_at']}\n")
    _people(env, out)
    return 0


def cmd_list(c: ZuvoSign, a: argparse.Namespace, out: TextIO) -> int:
    if not 1 <= a.limit <= 100:
        raise UsageError("--limit is 1 to 100.")
    page = c.envelopes.list(limit=a.limit, status=a.status)
    if a.json:
        _dump(page, out)
        return 0
    if not page["data"]:
        out.write("No envelopes.\n")
    for e in page["data"]:
        out.write(f"{e['id']}  {e['status']:<9}  {e['created_at'][:10]}  {e['title']}\n")
    return 0


def cmd_download(c: ZuvoSign, a: argparse.Namespace, out: TextIO) -> int:
    target = a.out
    if target and os.path.exists(target) and not os.path.isdir(target) and not a.force:
        raise UsageError(f"{target} already exists. Add --force to replace it.")
    data = c.envelopes.download(a.id, file=a.file)
    path = target or data.file_name
    if os.path.isdir(path):
        path = os.path.join(path, data.file_name)
    if os.path.exists(path) and not a.force:
        raise UsageError(f"{path} already exists. Add --force to replace it, or give --out.")
    data.save_to(path, overwrite=True)
    out.write(f"Saved {path} ({len(data)} bytes).\n")
    return 0


def cmd_verify(c: ZuvoSign, a: argparse.Namespace, out: TextIO) -> int:
    if not os.path.isfile(a.file):
        raise UsageError(f"No file at {a.file}.")
    res = c.verify(a.file)
    if a.json:
        _dump(res, out)
        return 0
    out.write(f"{os.path.basename(a.file)}: {res.get('overall')}\n")
    return 0


def cmd_whoami(c: ZuvoSign, a: argparse.Namespace, out: TextIO) -> int:
    u = c.usage.get()
    if a.json:
        _dump(u, out)
        return 0
    lim = u.get("limits") or {}
    out.write(f"Key mode: {u['mode']}\nMonth: {u['month']}\nDocuments: {u['documents']:g} of {lim.get('documents_per_month', 0):g}\nCalls: {u['calls']:g}\n")
    if u.get("plan_ends_at"):
        out.write(f"Plan ends: {u['plan_ends_at']}\n")
    return 0


COMMANDS = {"send": cmd_send, "status": cmd_status, "list": cmd_list, "download": cmd_download, "verify": cmd_verify, "whoami": cmd_whoami}


def main(argv: Optional[Sequence[str]] = None, *, env: Optional[Mapping[str, str]] = None, stdout: Optional[TextIO] = None, stderr: Optional[TextIO] = None) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = _parser()
    try:
        a = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else 2
    if not a.command:
        parser.print_help(out)
        return 2
    try:
        with _client(os.environ if env is None else env) as c:
            return COMMANDS[a.command](c, a, out)
    except (UsageError, ConfigurationError) as e:
        err.write(f"zuvosign: {e}\n")
        return 2
    except APIError as e:
        rid = f" (request {e.request_id})" if e.request_id else ""
        err.write(f"zuvosign: {e}{rid}\n")
        return 1
    except ZuvoSignError as e:
        err.write(f"zuvosign: {e}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
