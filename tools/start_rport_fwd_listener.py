#!/usr/bin/env python3
"""Start a reverse port forward listener on the implant."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Start a reverse port forward listener on the implant.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--bind-address", required=True, help="Bind host (e.g. 127.0.0.1 or 127.0.0.1:8080)")
    p.add_argument("--bind-port", required=True, type=int, help="Port to bind on the implant")
    p.add_argument("--forward-address", required=True, help="Forward host (e.g. 10.0.0.1 or 10.0.0.1:80)")
    p.add_argument("--forward-port", required=True, type=int, help="Port to forward to")
    return p

async def run(args):
    from sliver.protobuf import sliver_pb2
    bind_address = args.bind_address
    forward_address = args.forward_address
    if ":" not in bind_address:
        bind_address = f"{bind_address}:{args.bind_port}"
    if ":" not in forward_address:
        forward_address = f"{forward_address}:{args.forward_port}"
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    req = sliver_pb2.RportFwdStartListenerReq(
        BindAddress=bind_address, forwardAddress=forward_address,
        forwardPort=args.forward_port, BindPort=args.bind_port,
    )
    result = await interactive._stub.StartRportFwdListener(interactive._request(req), timeout=interactive.timeout)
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
