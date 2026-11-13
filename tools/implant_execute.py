#!/usr/bin/env python3
"""Execute a command on the implant's host."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Execute a command on the implant's host.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--exe", required=True, help="Command/binary to execute")
    p.add_argument("--args", default=None, metavar="ARGS", help="Arguments string; use = syntax for flags: --args='-a -v'")
    p.add_argument("--no-output", action="store_true", help="Do not capture stdout")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    import shlex
    cmd_args = shlex.split(args.args) if args.args else []
    result = await interactive.execute(args.exe, cmd_args, output=not args.no_output)
    import asyncio as _asyncio
    if isinstance(result, _asyncio.Future):
        print(json.dumps({"status": "task_queued", "note": "Beacon task queued."}))
        return
    d = _pb(result)
    if result.Stdout:
        try:
            d["Stdout"] = result.Stdout.decode("utf-8", errors="replace")
        except Exception:
            pass
    if result.Stderr:
        try:
            d["Stderr"] = result.Stderr.decode("utf-8", errors="replace")
        except Exception:
            pass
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
