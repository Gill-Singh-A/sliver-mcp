#!/usr/bin/env python3
"""Start a WireGuard C2 listener."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Start a WireGuard C2 listener.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--tun-ip", required=True, help="Virtual TUN IP address")
    p.add_argument("--port", type=int, default=53, help="UDP port (default: 53)")
    p.add_argument("--n-port", type=int, default=8888, help="Virtual TUN port (default: 8888)")
    p.add_argument("--key-port", type=int, default=1337, help="Key exchange port (default: 1337)")
    p.add_argument("--persistent", action="store_true", help="Auto-start with server")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    result = await client.start_wg_listener(
        tun_ip=args.tun_ip, port=args.port, n_port=args.n_port,
        key_port=args.key_port, persistent=args.persistent,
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
