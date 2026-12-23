"""Send three documents at the same time with the async client.

    export ZUVOSIGN_API_KEY=zs_test_...
    python examples/async_send.py nda.pdf
"""

import asyncio
import sys

from zuvosign import AsyncZuvoSign

PEOPLE = [
    ("Omar Haddad", "omar.haddad+sign@example.com"),
    ("Mia Chen", "mia.chen+sign@example.com"),
    ("Jonas Weber", "jonas.weber+sign@example.com"),
]


async def send_one(client: AsyncZuvoSign, path: str, name: str, email: str) -> str:
    envelope = await client.envelopes.create(
        title=f"Mutual NDA for {name}",
        recipients=[{"name": name, "email": email}],
        fields=[{"recipient": 0, "type": "signature", "page": 1, "x": 72, "y": 96, "width": 180, "height": 44}],
        files=[path],
        send=True,
    )
    return f"{envelope['id']} {envelope['status']} {name}"


async def main(path: str) -> None:
    async with AsyncZuvoSign() as client:
        for line in await asyncio.gather(*(send_one(client, path, n, e) for n, e in PEOPLE)):
            print(line)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "nda.pdf"))
