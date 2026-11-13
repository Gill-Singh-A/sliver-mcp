#!/usr/bin/env python3
"""List pivot listeners on a session (session-only)."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="List pivot listeners on a session (session-only).")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--session-id", required=True, help="Session ID (not beacon ID)")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    session = await interact_session(client, args.session_id)
    result = await session.pivot_listeners()
    print(json.dumps([_pb(p) for p in result], indent=2))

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
