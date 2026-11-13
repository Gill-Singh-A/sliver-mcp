#!/usr/bin/env python3
"""Start an HTTPS stager listener."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Start an HTTPS stager listener.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--host", required=True, help="Host interface to bind to")
    p.add_argument("--port", required=True, type=int, help="TCP port")
    p.add_argument("--file", required=True, help="Path to stage binary file to serve")
    p.add_argument("--acme", action="store_true", help="Use ACME for TLS certificate")
    return p

async def run(args):
    with open(args.file, "rb") as f:
        data = f.read()
    client = await get_client(args.config) if args.config else await get_client()
    result = await client.start_https_stager_listener(args.host, args.port, data, cert=b"", key=b"", acme=args.acme)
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
