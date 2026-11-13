#!/usr/bin/env python3
"""Get the content of a specific loot entry."""

import argparse, asyncio, base64, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Get the content of a specific loot entry.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--loot-id", required=True, help="Loot ID to retrieve")
    p.add_argument("--output", default=None, help="Save loot file data to this path")
    return p

async def run(args):
    from sliver.protobuf import client_pb2
    client = await get_client(args.config) if args.config else await get_client()
    result = await client._stub.LootContent(client_pb2.Loot(LootID=args.loot_id))
    d = _pb(result)
    if result.File and result.File.Data:
        if args.output:
            with open(args.output, "wb") as f:
                f.write(result.File.Data)
            d["File"]["Data"] = f"<saved to {args.output}, {len(result.File.Data)} bytes>"
        else:
            d["File"]["Data"] = base64.b64encode(result.File.Data).decode()
    print(json.dumps(d, indent=2))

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
