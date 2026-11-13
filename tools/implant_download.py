#!/usr/bin/env python3
"""Download a file from the implant's host."""

import argparse, asyncio, base64, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Download a file from the implant's host. Binary data saved to --output or printed as base64.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--path", required=True, help="Remote file path to download")
    p.add_argument("--recursive", action="store_true", help="Download directories recursively")
    p.add_argument("--output", default=None, help="Save downloaded file to this local path")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    result = await interactive.download(args.path, recurse=args.recursive)
    import asyncio as _asyncio
    if isinstance(result, _asyncio.Future):
        print(json.dumps({"status": "task_queued", "note": "Beacon task queued. Check beacon tasks for result."}))
        return
    d = _pb(result)
    if result.Data:
        if args.output:
            with open(args.output, "wb") as f:
                f.write(result.Data)
            d["Data"] = f"<saved to {args.output}, {len(result.Data)} bytes>"
        else:
            d["Data"] = base64.b64encode(result.Data).decode()
            d["_data_size_bytes"] = len(result.Data)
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
