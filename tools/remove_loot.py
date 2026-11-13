#!/usr/bin/env python3
"""Remove loot from the server."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from tools._client import get_client

def build_parser():
    p = argparse.ArgumentParser(description="Remove loot from the server.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--loot-id", required=True, help="Loot ID to remove")
    return p

async def run(args):
    from sliver.protobuf import client_pb2
    client = await get_client(args.config) if args.config else await get_client()
    await client._stub.LootRm(client_pb2.Loot(LootID=args.loot_id))
    print(json.dumps({"status": "removed", "loot_id": args.loot_id}))

def main():
    args = build_parser().parse_args()
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(json.dumps({"error": type(e).__name__, "message": str(e)}), file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
