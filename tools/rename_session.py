#!/usr/bin/env python3
"""Rename a session."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from tools._client import get_client

def build_parser():
    p = argparse.ArgumentParser(description="Rename a session.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--session-id", required=True, help="Session ID to rename")
    p.add_argument("--name", required=True, help="New name for the session")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    await client.rename_session(args.session_id, args.name)
    print(json.dumps({"status": "success", "session_id": args.session_id, "new_name": args.name}))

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
