# Changelog

## Not released yet

- `labels.list()`, `labels.create()`, `labels.update()`, `labels.delete()` and `envelopes.set_labels()`, and the list
  filters `label`, `sent_after`, `sent_before`, `completed_after`, `completed_before` and `person`. Labels are turned
  on per account; until then these answer 404 (the routes) or 400 with the code `organiser_off` (the filters).

## 0.2.0 (23 Dec 2026)

- New client built from the API's OpenAPI document: `ZuvoSign` and `AsyncZuvoSign`, typed answers (`zuvosign.types`).
- Every `/v1` route as a method: envelopes, recipients, templates, verify, events, webhook endpoints, test mode,
  usage, team, contacts and brand, plus `client.request()` for any route.
- Retries on network errors, 429 and 5xx with Retry-After (seconds or a date), backoff and jitter; one
  Idempotency-Key per write, kept for every retry.
- Files from a path, bytes, a binary file object or a `(name, data)` tuple, sent as multipart.
- `list_all()` and `client.paginate()` for every page; `events.list_all()` follows `next_after`.
- Errors by type: `InvalidRequestError`, `AuthenticationError`, `PermissionDeniedError`, `PlanLimitError`,
  `RateLimitError`, `IdempotencyError`, `ServerError`, `APIConnectionError`, `APITimeoutError`.
- `zuvosign.webhooks.verify()` and `sign()`, with more than one secret while a secret rolls.
- The `zuvosign` command: send, status, list, download, verify, whoami.
- While the events feed is not open for an account, `events.list` raises an `InvalidRequestError` with the code
  `events_feed_off` and a plain message, instead of a bare 404.

## 0.1.0

- First preview, not published.
