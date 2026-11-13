#!/usr/bin/env python3
"""Delete an implant profile by name (pre-checks existence)."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from tools._client import get_client

def build_parser():
    p = argparse.ArgumentParser(description="Delete an implant profile by name.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--name", required=True, help="Name of the profile to delete")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    profiles = await client.implant_profiles()
    if not any(p.Name == args.name for p in profiles):
        print(json.dumps({"error": "ProfileNotFound", "message": f"Profile '{args.name}' does not exist. Available: {[p.Name for p in profiles]}"}))
        return
    await client.delete_implant_profile(args.name)
    print(json.dumps({"status": "deleted", "profile_name": args.name}))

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
