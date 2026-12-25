# ZuvoSign for Python

The official Python client for the [ZuvoSign](https://zuvosign.com/developers) e-signature API. Send documents for
signature, follow them, download the signed files and verify signed PDFs, from a script, a web app or the command line.

- Sync and async clients, typed answers (`py.typed`)
- Retries with backoff that honour `Retry-After`, and an `Idempotency-Key` on every write
- Files from a path, bytes or a file object
- Every page of a list with one loop
- Webhook signature checks
- A `zuvosign` command

Python 3.9 or newer. One dependency: `httpx`.

## Install

```bash
pip install zuvosign
```

## Your first request

Make a test key (it starts with `zs_test_`) under Developers on zuvosign.com. Give the key the
Download files permission too if you want to get the signed PDF. Then:

```bash
export ZUVOSIGN_API_KEY=zs_test_...
```

```python
from zuvosign import ZuvoSign

client = ZuvoSign()  # reads ZUVOSIGN_API_KEY

envelope = client.envelopes.create(
    title="Supplier agreement",
    recipients=[{"name": "Lena Ortiz", "email": "lena.ortiz+sign@example.com"}],
    fields=[{"recipient": 0, "type": "signature", "page": 1, "x": 72, "y": 96, "width": 180, "height": 44}],
    files=["supplier-agreement.pdf"],
    send=True,
)
print(envelope["id"], envelope["status"])
```

You can also pass the key yourself: `ZuvoSign(api_key="zs_test_...")`. Keep it on your server: never put it in a
browser or a mobile app.

### Test mode

A test key never emails anyone, and test keys are free with any account. People act by themselves when their address has a tag
before the @:

| Address | What happens |
|---|---|
| `lena.ortiz+sign@example.com` | signs |
| `lena.ortiz+decline@example.com` | declines |
| `lena.ortiz+bounce@example.com` | the email bounces |

Read the emails test mode would have sent, move the test clock, and clear your test data:

```python
inbox = client.test_mode.mail(limit=10)
for mail in inbox["data"]:
    print(mail["to"], mail["subject"])

client.test_mode.clock(hours=72)  # reminders and expiry happen now
client.test_mode.delete_data()
```

## Envelopes step by step

```python
draft = client.envelopes.create(
    title="Office lease",
    recipients=[
        {"name": "Omar Haddad", "email": "omar.haddad@example.com"},
        {"name": "Mia Chen", "email": "mia.chen@example.com", "role": "cc"},
    ],
    files=["office-lease.pdf"],
)

signer = draft["recipients"][0]
pages = draft["documents"][0]["page_count"]
client.envelopes.set_fields(draft["id"], [
    {"recipient_id": signer["id"], "type": "signature", "page": pages, "x": 72, "y": 96, "width": 180, "height": 44},
    {"recipient_id": signer["id"], "type": "date", "page": pages, "x": 72, "y": 72},
])
client.envelopes.send(draft["id"])

envelope = client.envelopes.get(draft["id"])
print(envelope["status"], [r["status"] for r in envelope["recipients"]])
```

Every method takes a dict, keyword arguments, or both:

```python
client.envelopes.update(draft["id"], {"title": "Office lease 2027"}, message="Please sign by Friday.")
```

## Files

A file can be a path, `bytes`, a file object opened in binary mode, or a `(name, data)` tuple:

```python
client.envelopes.create(title="Two files", files=[
    "contract.pdf",
    ("annex-a.pdf", open("annex.pdf", "rb")),
])
client.envelopes.add_document(draft["id"], ("price-list.pdf", pdf_bytes))
```

Files go as `multipart/form-data`: each file in a part named `file`, the rest of the request as JSON in a part named
`data`. At most 10 files of 50 MB each; the client refuses bigger ones before it sends anything.

### Downloads

Downloads return `bytes` with the file name the API gave and a `save_to()` helper that does not replace a file
unless you ask:

```python
signed = client.envelopes.download(envelope["id"], file="signed")  # or original, audit_trail, zip
signed.save_to("office-lease-signed.pdf")
signed.save_to("office-lease-signed.pdf", overwrite=True)
```

### Verify a signed PDF

```python
result = client.verify("signed.pdf")
print(result["overall"])  # the overall answer; result["report"] has every detail
```

## Every page of a list

`list()` returns one page (`data`, `has_more`, `next_cursor`). `list_all()` walks every page for you:

```python
for envelope in client.envelopes.list_all(status="completed"):
    print(envelope["id"], envelope["title"])

# any list method
for delivery in client.paginate(client.webhook_endpoints.deliveries, "whe_...", limit=50):
    print(delivery["status"])
```

Events use `after` and `next_after` the same way:

```python
for event in client.events.list_all(after=last_sequence_seen):
    handle(event)
```

The events feed is opened account by account. Until it is open for yours, `client.events.list` raises an
`InvalidRequestError` with the code `events_feed_off`, and webhooks still deliver every event.

## Errors

Every error is a `zuvosign.ZuvoSignError`. An answer from the API raises a subclass of `APIError`, picked by the
error's type:

| Class | When |
|---|---|
| `InvalidRequestError` | 400, 404, 409, 413, 415, 422 |
| `AuthenticationError` | 401: the key is missing, wrong, revoked or expired |
| `PermissionDeniedError` | 403 |
| `PlanLimitError` | a plan limit (403), or a balance that cannot pay (402) |
| `RateLimitError` | 429 |
| `IdempotencyError` | an `Idempotency-Key` problem |
| `ServerError` | 5xx |
| `APIConnectionError`, `APITimeoutError` | no answer |
| `ConfigurationError` | a wrong key, base URL or argument, found before sending |

```python
from zuvosign import InvalidRequestError, RateLimitError

try:
    client.envelopes.get("env_00000000000000000000000000000000")
except InvalidRequestError as e:
    print(e)             # [404] No envelope has that id.
    print(e.status, e.code, e.param, e.request_id, e.doc_url)
except RateLimitError as e:
    print("wait", e.retry_after, "seconds")
```

Every error has `status`, `type`, `code`, `message`, `param`, `request_id`, `doc_url`, `retry_after` and `body`. Give
us the `request_id` when you write about a problem. An answer that is not the API's error shape (a proxy's page, for
example) still raises an `APIError`, with the code `http_<status>`.

The raw answer of the last call is on `client.last_response` (`status`, `headers`, `request_id`).

## Retries and idempotency

The client retries network errors, 429, 500, 502, 503 and 504, up to 3 times (`max_retries=`). It waits as long as
`Retry-After` says (seconds or a date); without it, 0.5 s doubling to at most 30 s, a little less at random. A wait
over 120 seconds is not slept: the error is raised with `retry_after` set. Other 4xx answers are never retried.

Every write (POST, PUT, PATCH, DELETE) carries an `Idempotency-Key`, the same on every retry, so a retry never sends a
document twice. Pass your own to make a write safe across restarts of your program too:

```python
client.envelopes.create(title="Invoice 1182", files=["invoice-1182.pdf"], idempotency_key="invoice-1182")
client.envelopes.create(title="Invoice 1182", files=["invoice-1182.pdf"], idempotency_key="invoice-1182")
print(client.last_response.headers["Idempotent-Replayed"])  # true: the first answer, not a second envelope
```

Other options: `timeout=60` (seconds per try), `base_url=` (or `ZUVOSIGN_BASE_URL`; https only, http only for
localhost), `api_version="2026-12-17"` (sent as `ZuvoSign-Version`), `transport=` or `http_client=` for proxies and
tests.

## Webhooks

Add an endpoint once and keep its secret (it is shown only in this answer):

```python
endpoint = client.webhook_endpoints.create(
    url="https://hooks.example.com/zuvosign",
    events=["envelope.completed", "envelope.declined"],
)
print(endpoint["secret"])  # whsec_..., store it with your other secrets
```

Check every request with `zuvosign.webhooks.verify()` before you trust it. Give it the raw body exactly as received:

### Flask

```python
import os
from flask import Flask, abort, request
from zuvosign import SignatureVerificationError, webhooks

app = Flask(__name__)

@app.post("/zuvosign")
def zuvosign_webhook():
    try:
        event = webhooks.verify(request.get_data(), request.headers.get("ZuvoSign-Signature"), os.environ["ZUVOSIGN_WEBHOOK_SECRET"])
    except SignatureVerificationError:
        abort(400)
    if event["type"] == "envelope.completed":
        print("signed:", event["data"]["envelope"]["id"])
    return "", 200
```

### FastAPI

```python
import os
from fastapi import FastAPI, HTTPException, Request
from zuvosign import SignatureVerificationError, webhooks

app = FastAPI()

@app.post("/zuvosign")
async def zuvosign_webhook(request: Request):
    body = await request.body()
    try:
        event = webhooks.verify(body, request.headers.get("zuvosign-signature"), os.environ["ZUVOSIGN_WEBHOOK_SECRET"])
    except SignatureVerificationError:
        raise HTTPException(status_code=400)
    if event["type"] == "envelope.completed":
        print("signed:", event["data"]["envelope"]["id"])
    return {"ok": True}
```

`verify()` refuses a signature more than 5 minutes from now (`tolerance=`). While you roll a secret the header holds
one signature per secret, and either matches; you can also pass a list: `webhooks.verify(body, header, [old, new])`.
The same event can arrive more than once: skip an `event["id"]` you have already handled. Missed some? Read them
again with `client.events.list_all(after=...)`.

For your tests, `webhooks.sign(body, secret)` makes a valid header.

## Async

```python
import asyncio
from zuvosign import AsyncZuvoSign

async def main():
    async with AsyncZuvoSign() as client:
        envelope = await client.envelopes.get("env_...")
        async for e in client.envelopes.list_all(status="sent"):
            print(e["id"])

asyncio.run(main())
```

`AsyncZuvoSign` has the same methods and options as `ZuvoSign`, each one awaited.

## Any other route

```python
page = client.request("GET", "/v1/envelopes", query={"limit": 5})
```

## The command line

The package installs a `zuvosign` command (also `python -m zuvosign`). It reads the key only from the environment,
so it never lands in your shell history.

```bash
export ZUVOSIGN_API_KEY=zs_test_...

zuvosign send contract.pdf --to "Lena Ortiz <lena.ortiz+sign@example.com>" --to omar.haddad+sign@example.com
zuvosign send nda.pdf --to "Mia Chen <mia.chen@example.com>" --title "Mutual NDA" --message "Thanks, Mia" --draft
zuvosign status env_...
zuvosign list --status completed --limit 20
zuvosign download env_... --file signed --out contract-signed.pdf
zuvosign verify contract-signed.pdf
zuvosign whoami
```

`send` makes a draft with your files and people, puts a signature box and a date for each signer at the bottom of
the last page of the first file (two to a row), then sends it; `--draft` stops before sending. `--to` with only an
email names the person after the part before the @. Add `--json` to print the whole answer. Exit codes: 0 done, 1 the
API refused or could not be reached, 2 a usage error.

## Types

Answers are plain dicts, typed with `TypedDict`s generated from the API's OpenAPI document:

```python
from zuvosign.types import Envelope, WebhookEvent
```

## Links

- API reference and guides: https://zuvosign.com/developers/docs
- Security: see SECURITY.md
- Licence: MIT
