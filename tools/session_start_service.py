#!/usr/bin/env python3
"""Create and start a Windows service (Windows only, session-only)."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Create and start a Windows service (Windows only, session-only). Returns UNIMPLEMENTED on Linux/macOS.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--session-id", required=True, help="Session ID (not beacon ID)")
    p.add_argument("--name", required=True, help="Service name")
    p.add_argument("--description", required=True, help="Service description")
    p.add_argument("--exe", required=True, help="Path to service executable")
    p.add_argument("--hostname", default="", help="Target hostname")
    p.add_argument("--arguments", default="", help="Service start arguments")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    session = await interact_session(client, args.session_id)
    result = await session.start_service(
        name=args.name, description=args.description, exe=args.exe,
        hostname=args.hostname, arguments=args.arguments,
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
