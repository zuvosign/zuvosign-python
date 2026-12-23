"""Download the signed file of every completed envelope into a folder.

    export ZUVOSIGN_API_KEY=zs_test_...
    python examples/list_and_download.py signed-files
"""

import os
import sys

from zuvosign import ZuvoSign


def main(folder: str) -> None:
    os.makedirs(folder, exist_ok=True)
    with ZuvoSign() as client:
        for envelope in client.envelopes.list_all(status="completed"):
            data = client.envelopes.download(envelope["id"], file="signed")
            target = os.path.join(folder, f"{envelope['id']}.pdf")
            if os.path.exists(target):
                continue
            data.save_to(target)
            print(f"{envelope['title']}: saved {target}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "signed-files")
