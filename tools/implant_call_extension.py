#!/usr/bin/env python3
"""Call a registered extension on the implant."""

import argparse, asyncio, base64, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Call a registered extension on the implant.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--name", required=True, help="Extension name")
    p.add_argument("--export", default="", help="Exported function name to call")
    p.add_argument("--args-file", default=None, help="File containing binary arguments to pass")
    p.add_argument("--output", default=None, help="Save binary output to this file")
    return p

async def run(args):
    from sliver.protobuf import sliver_pb2
    call_args = b""
    if args.args_file:
        with open(args.args_file, "rb") as f:
            call_args = f.read()
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    req = sliver_pb2.CallExtensionReq(
        Name=args.name,
        Export=args.export,
        Args=call_args,
    )
    result = await interactive._stub.CallExtension(interactive._request(req), timeout=interactive.timeout)
    import asyncio as _asyncio
    if isinstance(result, _asyncio.Future):
        print(json.dumps({"status": "task_queued", "note": "Beacon task queued."}))
        return
    d = _pb(result)
    output = getattr(result, "Output", b"") or b""
    if output:
        if args.output:
            with open(args.output, "wb") as f:
                f.write(output)
            d["output_saved_to"] = args.output
        else:
            d["output_base64"] = base64.b64encode(output).decode()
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
