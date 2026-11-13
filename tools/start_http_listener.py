#!/usr/bin/env python3
"""Start an HTTP C2 listener."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Start an HTTP C2 listener.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--host", default="0.0.0.0", help="Host interface (default: 0.0.0.0)")
    p.add_argument("--port", type=int, default=80, help="TCP port (default: 80)")
    p.add_argument("--website", default="", help="Website name to host")
    p.add_argument("--domain", default="", help="Domain name for the HTTP server")
    p.add_argument("--persistent", action="store_true", help="Auto-start with server")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    result = await client.start_http_listener(
        host=args.host, port=args.port, website=args.website,
        domain=args.domain, persistent=args.persistent,
    )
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
