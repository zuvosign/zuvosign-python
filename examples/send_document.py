"""Send a PDF for signature with one signature box and a date, in one script.

    export ZUVOSIGN_API_KEY=zs_test_...
    python examples/send_document.py supplier-agreement.pdf

With a test key nobody is emailed; the +sign address below signs by itself, so you can watch the whole flow.
"""

import sys

from zuvosign import ZuvoSign, ZuvoSignError


def main(path: str) -> None:
    client = ZuvoSign()  # the key from ZUVOSIGN_API_KEY
    envelope = client.envelopes.create(
        title="Supplier agreement",
        message="Hello Lena, please sign the supplier agreement. Thank you!",
        recipients=[{"name": "Lena Ortiz", "email": "lena.ortiz+sign@example.com"}],
        files=[path],
        external_id="PO-2026-0418",
    )
    signer = envelope["recipients"][0]
    width, height = envelope["documents"][0]["page_sizes"][-1]
    last_page = envelope["documents"][0]["page_count"]
    client.envelopes.set_fields(
        envelope["id"],
        [
            {"recipient_id": signer["id"], "type": "signature", "page": last_page, "x": 72, "y": 96, "width": 180, "height": 44},
            {"recipient_id": signer["id"], "type": "date", "page": last_page, "x": 72, "y": 72, "width": 120, "height": 18},
        ],
    )
    sent = client.envelopes.send(envelope["id"])
    print(f"Sent {sent['id']} ({sent['status']}) on a {width:g} x {height:g} page.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python examples/send_document.py <file.pdf>")
    try:
        main(sys.argv[1])
    except ZuvoSignError as e:
        sys.exit(f"ZuvoSign said: {e}")
