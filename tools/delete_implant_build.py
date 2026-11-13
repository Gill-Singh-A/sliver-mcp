#!/usr/bin/env python3
"""Delete a historical implant build by name (pre-checks existence)."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from tools._client import get_client

def build_parser():
    p = argparse.ArgumentParser(description="Delete a historical implant build by name.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--name", required=True, help="Name of the implant build to delete")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    builds = await client.implant_builds()
    if args.name not in builds:
        print(json.dumps({"error": "BuildNotFound", "message": f"Build '{args.name}' does not exist. Available: {list(builds.keys())}"}))
        return
    await client.delete_implant_build(args.name)
    print(json.dumps({"status": "deleted", "implant_name": args.name}))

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
