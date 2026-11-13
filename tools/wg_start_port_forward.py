#!/usr/bin/env python3
"""Start WireGuard port forwarding on an implant (WG transport required)."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Start WireGuard port forwarding. Requires WireGuard transport implant.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--local-port", required=True, type=int, help="Local port")
    p.add_argument("--remote-address", required=True, help="Remote address:port to forward to")
    return p

async def run(args):
    from sliver.protobuf import sliver_pb2
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        sess = await client.session_by_id(args.implant_id)
        transport = sess.Transport if sess else ""
    else:
        beacon = await client.beacon_by_id(args.implant_id)
        transport = beacon.Transport if beacon else ""
    if "wg" not in transport.lower():
        print(json.dumps({"error": "NotWGTransport", "message": f"WireGuard tools require a WG transport implant. This implant uses '{transport or 'non-WG'}' transport."}), file=sys.stderr)
        sys.exit(1)
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    req = sliver_pb2.WGPortForwardStartReq(LocalPort=args.local_port, RemoteAddress=args.remote_address)
    result = await interactive._stub.WGStartPortForward(interactive._request(req), timeout=interactive.timeout)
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
