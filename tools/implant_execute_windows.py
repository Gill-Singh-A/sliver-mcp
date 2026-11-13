#!/usr/bin/env python3
"""Execute a command on a Windows implant (Windows only)."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Execute a command using Windows-specific API (Windows only).")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--path", required=True, help="Path to the executable")
    p.add_argument("--args", default="", metavar="ARGS", help="Arguments string; use = for flags: --args='/S /silent'")
    p.add_argument("--output", action="store_true", default=True, help="Capture output (default: true)")
    p.add_argument("--no-output", action="store_false", dest="output", help="Do not capture output")
    p.add_argument("--use-token", action="store_true", default=False, help="Use current token for execution")
    p.add_argument("--ppid", type=int, default=0, help="Parent process ID to spoof")
    return p

async def run(args):
    from sliver.protobuf import sliver_pb2
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    req = sliver_pb2.ExecuteWindowsReq(
        Path=args.path,
        Args=args.args or "",
        Output=args.output,
        UseToken=args.use_token,
        PPid=args.ppid,
    )
    result = await interactive._stub.ExecuteWindows(interactive._request(req), timeout=interactive.timeout)
    import asyncio as _asyncio
    if isinstance(result, _asyncio.Future):
        print(json.dumps({"status": "task_queued", "note": "Beacon task queued."}))
        return
    print(json.dumps(_pb(result), indent=2))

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
