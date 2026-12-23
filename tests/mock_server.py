"""A small stand-in for the ZuvoSign API (http.server in a thread), for the unit tests.

It keeps envelopes in memory, answers in the API's shapes and error shape, replays Idempotency-Keys, and can be told
to answer the next requests with anything (status, body, headers) to test retries and errors.
"""

from __future__ import annotations

import email.parser
import email.policy
import json
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

PDF = b"%PDF-1.7\n% a tiny test file\n%%EOF\n"


def error(status: int, code: str, message: str, param: Optional[str] = None, rid: str = "req_mock") -> Dict[str, Any]:
    types = {401: "authentication_error", 403: "permission_error", 429: "rate_limit_error"}
    t = "idempotency_error" if code.startswith("idempotency_") else types.get(status, "api_error" if status >= 500 else "invalid_request_error")
    return {"error": {"type": t, "code": code, "message": message, "param": param, "request_id": rid, "doc_url": f"https://zuvosign.com/developers/docs/errors#{code}"}}


def parse_multipart(content_type: str, body: bytes) -> Tuple[Optional[str], List[Tuple[str, str, bytes]]]:
    """(the data part's text, [(part name, file name, bytes)])."""
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    data = None
    files: List[Tuple[str, str, bytes]] = []
    for part in msg.iter_parts():  # type: ignore[attr-defined]
        name = part.get_param("name", header="content-disposition")
        filename = part.get_param("filename", header="content-disposition")
        payload = part.get_payload(decode=True) or b""
        if filename is not None:
            files.append((name, filename, payload))
        elif name == "data":
            data = payload.decode("utf-8")
        else:
            files.append((name, "", payload))
    return data, files


class Mock:
    def __init__(self) -> None:
        self.requests: List[Dict[str, Any]] = []
        self.forced: List[Dict[str, Any]] = []
        self.envelopes: Dict[str, Dict[str, Any]] = {}
        self.order: List[str] = []
        self.idem: Dict[str, Tuple[str, int, Any]] = {}
        self.events = [{"id": f"evt_{i:032x}", "object": "event", "sequence": i, "type": "envelope.sent", "created": "2026-12-20T10:00:00.000Z", "mode": "test", "api_version": "2026-12-17", "data": {}} for i in range(1, 6)]
        self.endpoints: Dict[str, Dict[str, Any]] = {}
        self.lock = threading.Lock()
        mock = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a: Any) -> None:
                pass

            def do_GET(self) -> None:
                mock.handle(self)

            do_POST = do_PUT = do_PATCH = do_DELETE = do_GET

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def reset(self) -> None:
        with self.lock:
            self.requests.clear()
            self.forced.clear()
            self.envelopes.clear()
            self.order.clear()
            self.idem.clear()
            self.endpoints.clear()

    def force(self, match: str, status: int, body: Any = None, headers: Optional[Dict[str, str]] = None, times: int = 1) -> None:
        """Answer the next `times` requests whose "METHOD /path" starts with `match` with this."""
        self.forced.append({"match": match, "status": status, "body": body if body is not None else {}, "headers": headers or {}, "times": times})

    # ----------------------------------------------------------------- serving
    def handle(self, h: BaseHTTPRequestHandler) -> None:
        length = int(h.headers.get("Content-Length") or 0)
        body = h.rfile.read(length) if length else b""
        u = urlsplit(h.path)
        rec = {
            "method": h.command,
            "path": u.path,
            "query": {k: v[0] for k, v in parse_qs(u.query).items()},
            "headers": {k.lower(): v for k, v in h.headers.items()},
            "body": body,
        }
        with self.lock:
            self.requests.append(rec)
        status, payload, headers = self.route(rec)
        if isinstance(payload, bytes):
            data = payload
            ctype = headers.pop("Content-Type", "application/pdf")
        elif isinstance(payload, str):
            data = payload.encode()
            ctype = headers.pop("Content-Type", "text/html")
        else:
            data = json.dumps(payload).encode()
            ctype = "application/json"
        h.send_response(status)
        h.send_header("Content-Type", ctype)
        h.send_header("Content-Length", str(len(data)))
        h.send_header("Request-Id", "req_" + uuid.uuid4().hex[:20])
        for k, v in headers.items():
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(data)

    def route(self, rec: Dict[str, Any]) -> Tuple[int, Any, Dict[str, str]]:
        key = f"{rec['method']} {rec['path']}"
        with self.lock:
            for f in self.forced:
                if key.startswith(f["match"]):
                    f["times"] -= 1
                    if f["times"] <= 0:
                        self.forced.remove(f)
                    return f["status"], f["body"], dict(f["headers"])
        auth = rec["headers"].get("authorization", "")
        if not re.match(r"^Bearer zs_(test|live)_\S+$", auth):
            return 401, error(401, "invalid_api_key", "The key is not one we know."), {}
        idem = rec["headers"].get("idempotency-key")
        if idem and rec["method"] != "GET":
            fingerprint = key + "\n" + rec["body"].decode("latin-1")
            with self.lock:
                prev = self.idem.get(idem)
            if prev:
                if prev[0] != fingerprint and "multipart" not in rec["headers"].get("content-type", ""):
                    return 409, error(409, "idempotency_key_reused", "This Idempotency-Key was used with a different request."), {}
                return prev[1], prev[2], {"Idempotent-Replayed": "true"}
            status, payload, headers = self.dispatch(rec)
            if status < 500 and not isinstance(payload, bytes):
                with self.lock:
                    self.idem[idem] = (fingerprint, status, payload)
            return status, payload, headers
        return self.dispatch(rec)

    def body_of(self, rec: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Tuple[str, str, bytes]]]:
        ctype = rec["headers"].get("content-type", "")
        if ctype.startswith("multipart/form-data"):
            data, files = parse_multipart(ctype, rec["body"])
            return (json.loads(data) if data else {}), files
        if rec["body"]:
            return json.loads(rec["body"].decode()), []
        return {}, []

    def view(self, e: Dict[str, Any]) -> Dict[str, Any]:
        return json.loads(json.dumps(e))

    def dispatch(self, rec: Dict[str, Any]) -> Tuple[int, Any, Dict[str, str]]:
        m, p, q = rec["method"], rec["path"], rec["query"]
        missing = (404, error(404, "resource_missing", "No envelope has that id.", "id"), {})
        if m == "POST" and p == "/v1/envelopes":
            b, files = self.body_of(rec)
            eid = "env_" + uuid.uuid4().hex
            docs = [{"index": i, "file_name": f[1], "page_count": 2, "page_sizes": [[612, 792], [595, 842]], "sha256": "0" * 64, "signed_sha256": None, "signed_available": False} for i, f in enumerate(files)]
            people = [
                {"id": "rcp_" + uuid.uuid4().hex, "object": "recipient", "name": r["name"], "email": r["email"], "role": r.get("role", "signer"), "order": i + 1, "status": "waiting", "delivery": "email", "language": None, "is_turn": False, "sent_at": None, "viewed_at": None, "signed_at": None, "declined_at": None, "decline_reason": None, "delivery_problem": None}
                for i, r in enumerate(b.get("recipients", []))
            ]
            e = {"id": eid, "object": "envelope", "mode": "test", "title": b.get("title", "Untitled"), "status": "sent" if b.get("send") else "draft", "held": False, "scheduled_at": None, "sequential": False, "expires_in_days": 30, "reminder_days": [3], "created_at": "2026-12-20T10:00:00.000Z", "sent_at": None, "expires_at": None, "completed_at": None, "void_reason": None, "sealed": False, "external_id": b.get("external_id"), "metadata": b.get("metadata", {}), "documents": docs, "recipients": people, "fields": []}
            with self.lock:
                self.envelopes[eid] = e
                self.order.insert(0, eid)
            return 201, self.view(e), {}
        if m == "GET" and p == "/v1/envelopes":
            limit = int(q.get("limit", 25))
            ids = [i for i in self.order if not q.get("status") or self.envelopes[i]["status"] == q["status"]]
            start = 0
            if q.get("cursor"):
                if q["cursor"] not in ids:
                    return 400, error(400, "invalid_cursor", "The cursor is not one we gave out.", "cursor"), {}
                start = ids.index(q["cursor"]) + 1
            page = ids[start : start + limit]
            more = start + limit < len(ids)
            return 200, {"object": "list", "data": [self.view(self.envelopes[i]) for i in page], "has_more": more, "next_cursor": page[-1] if more else None}, {}
        mm = re.match(r"^/v1/envelopes/(env_[0-9a-f]+)(/.*)?$", p)
        if mm:
            e = self.envelopes.get(mm.group(1))
            rest = mm.group(2) or ""
            if e is None:
                return missing
            if m == "GET" and rest == "":
                return 200, self.view(e), {}
            if m == "PATCH" and rest == "":
                b, _ = self.body_of(rec)
                e.update(b)
                return 200, self.view(e), {}
            if m == "DELETE" and rest == "":
                with self.lock:
                    del self.envelopes[e["id"]]
                    self.order.remove(e["id"])
                return 200, {"id": e["id"], "object": "envelope", "deleted": True}, {}
            if m == "PUT" and rest == "/fields":
                b, _ = self.body_of(rec)
                e["fields"] = [{"id": "fld_" + uuid.uuid4().hex, "required": True, "label": None, "filled": False, **f} for f in b["fields"]]
                return 200, self.view(e), {}
            if m == "POST" and rest == "/send":
                e["status"] = "sent"
                return 200, self.view(e), {}
            if m == "GET" and rest == "/download":
                which = q.get("file", "signed")
                if which == "zip":
                    return 200, b"PK\x03\x04zip", {"Content-Type": "application/zip", "Content-Disposition": 'attachment; filename="envelope.zip"'}
                return 200, PDF, {"Content-Type": "application/pdf", "Content-Disposition": f'attachment; filename="{which}.pdf"'}
            if m == "GET" and rest == "/events":
                return 200, {"object": "list", "data": [], "has_more": False, "next_cursor": None}, {}
        if m == "POST" and p == "/v1/verify":
            b, files = self.body_of(rec)
            if not files and not b.get("content_base64"):
                return 400, error(400, "no_file", "Send the file to check.", "file"), {}
            return 200, {"object": "verification", "overall": "not_signed", "report": {"signatures": []}}, {}
        if m == "GET" and p == "/v1/usage":
            return 200, {"object": "usage", "mode": "test", "month": "2026-12", "documents": 3, "calls": 41, "limits": {"documents_per_month": 100, "requests_per_minute": 60, "concurrent": 4, "file_mb": 50, "webhook_endpoints": 3, "log_days": 30, "embedded": False}, "plan_ends_at": None}, {}
        if m == "GET" and p == "/v1/events":
            after = int(q.get("after", 0))
            limit = int(q.get("limit", 2))
            rows = [e for e in self.events if e["sequence"] > after]
            page = rows[:limit]
            return 200, {"object": "list", "data": page, "has_more": len(rows) > limit, "next_after": page[-1]["sequence"] if page else after}, {}
        if m == "POST" and p == "/v1/webhook-endpoints":
            b, _ = self.body_of(rec)
            wid = "whe_" + uuid.uuid4().hex
            w = {"id": wid, "object": "webhook_endpoint", "mode": "test", "url": b["url"], "description": None, "events": b["events"], "enabled": True, "disabled_reason": None, "secret_rolling_until": None, "last_success_at": None, "created_at": "2026-12-20T10:00:00.000Z"}
            self.endpoints[wid] = w
            return 201, {**w, "secret": "whsec_" + uuid.uuid4().hex}, {}
        if m == "GET" and p == "/v1/test/mail":
            return 200, {"object": "list", "has_more": False, "next_cursor": None, "data": []}, {}
        return 404, error(404, "route_not_found", f"There is no {m} {p}."), {}
