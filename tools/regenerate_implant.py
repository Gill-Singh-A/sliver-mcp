#!/usr/bin/env python3
"""Regenerate a previously built implant by name and save it."""

import argparse, asyncio, base64, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Regenerate a previously built implant by name.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--name", required=True, help="Name of the implant to regenerate")
    p.add_argument("--output", required=True, help="Path to save the regenerated binary")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    result = await client.regenerate_implant(args.name)
    d = _pb(result)
    if result.File and result.File.Data:
        with open(args.output, "wb") as f:
            f.write(result.File.Data)
        d["File"]["Data"] = f"<saved to {args.output}, {len(result.File.Data)} bytes>"
        d["File"]["_size_bytes"] = len(result.File.Data)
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
