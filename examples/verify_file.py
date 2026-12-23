"""Check the signatures of a signed PDF (or .p7m file).

    export ZUVOSIGN_API_KEY=zs_test_...
    python examples/verify_file.py signed.pdf
"""

import json
import sys

from zuvosign import ZuvoSign


def main(path: str) -> None:
    client = ZuvoSign()
    result = client.verify(path)
    print(f"Overall: {result['overall']}")
    print(json.dumps(result["report"], indent=2)[:2000])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python examples/verify_file.py <signed.pdf>")
    main(sys.argv[1])
