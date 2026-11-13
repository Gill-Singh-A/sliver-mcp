#!/usr/bin/env python3
"""Run an SSH command proxied through the implant."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Run an SSH command proxied through the implant.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--hostname", required=True, help="SSH target hostname")
    p.add_argument("--port", type=int, default=22, help="SSH port (default: 22)")
    p.add_argument("--command", required=True, help="Command to run")
    p.add_argument("--username", required=True, help="SSH username")
    p.add_argument("--password", default="", help="SSH password")
    p.add_argument("--private-key", default="", help="SSH private key (PEM string or path to key file)")
    return p

async def run(args):
    from sliver.protobuf import sliver_pb2
    priv_key = args.private_key
    if priv_key and os.path.isfile(priv_key):
        with open(priv_key, "r") as f:
            priv_key = f.read()
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    req = sliver_pb2.SSHCommandReq(
        Hostname=args.hostname,
        Port=args.port,
        Command=args.command,
        Username=args.username,
        Password=args.password,
        PrivKey=priv_key,
    )
    result = await interactive._stub.RunSSHCommand(interactive._request(req), timeout=interactive.timeout)
    import asyncio as _asyncio
    if isinstance(result, _asyncio.Future):
        print(json.dumps({"status": "task_queued", "note": "Beacon task queued."}))
        return
    d = _pb(result)
    stdout = getattr(result, "StdOut", "") or ""
    stderr = getattr(result, "StdErr", "") or ""
    d["stdout"] = stdout
    d["stderr"] = stderr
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
