#!/usr/bin/env python3
"""Kill/terminate a session."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from tools._client import get_client

def build_parser():
    p = argparse.ArgumentParser(description="Kill/terminate a session.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--session-id", required=True, help="Session ID to kill")
    p.add_argument("--force", action="store_true", help="Force kill the session")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    await client.kill_session(args.session_id, force=args.force)
    print(json.dumps({"status": "killed", "session_id": args.session_id}))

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
