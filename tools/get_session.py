#!/usr/bin/env python3
"""Get detailed information about a specific session."""

import argparse, asyncio, json, os, sys
from datetime import datetime
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def _ts(epoch):
    if epoch <= 0: return "never"
    return datetime.utcfromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S UTC")

def build_parser():
    p = argparse.ArgumentParser(description="Get detailed information about a specific session.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--session-id", required=True, help="Session ID to query")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    session = await client.session_by_id(args.session_id)
    if session is None:
        print(json.dumps({"error": f"Session {args.session_id} not found"}))
        return
    d = _pb(session)
    d["LastCheckin_str"] = _ts(session.LastCheckin)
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
