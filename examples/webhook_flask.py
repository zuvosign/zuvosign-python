"""Receive ZuvoSign webhooks in Flask and trust only signed requests.

    pip install flask zuvosign
    export ZUVOSIGN_WEBHOOK_SECRET=whsec_...
    flask --app examples/webhook_flask.py run --port 8000
"""

import os

from flask import Flask, abort, request

from zuvosign import SignatureVerificationError, webhooks

app = Flask(__name__)
SECRET = os.environ.get("ZUVOSIGN_WEBHOOK_SECRET", "")
handled = set()  # in a real app, keep this in your database


@app.post("/zuvosign/webhooks")
def zuvosign_webhook():  # type: ignore[no-untyped-def]
    try:
        event = webhooks.verify(request.get_data(), request.headers.get("ZuvoSign-Signature"), SECRET)
    except SignatureVerificationError:
        abort(400)
    if event["id"] in handled:  # the same event can arrive more than once
        return "", 200
    handled.add(event["id"])
    if event["type"] == "envelope.completed":
        envelope_id = event["data"]["envelope"]["id"]  # type: ignore[typeddict-item]
        print(f"{envelope_id} is signed by everyone: download the signed file now.")
    return "", 200
