#!/usr/bin/env python3
"""Write a value to the Windows registry (Windows only)."""

import argparse, asyncio, base64, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client, interact_session, interact_beacon

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(
        description="Write a value to the Windows registry (Windows only). Returns UNIMPLEMENTED on Linux/macOS.",
        epilog="reg-type: 1=REG_SZ 3=REG_BINARY 4=REG_DWORD 11=REG_QWORD",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--implant-id", required=True, help="Session or beacon ID")
    p.add_argument("--implant-type", default="session", choices=["session", "beacon"])
    p.add_argument("--hive", required=True, help="Registry hive")
    p.add_argument("--path", required=True, help="Registry path")
    p.add_argument("--key", required=True, help="Key name")
    p.add_argument("--string-value", default="", help="String value (REG_SZ)")
    p.add_argument("--byte-value-file", default=None, help="File to read binary value from (REG_BINARY)")
    p.add_argument("--dword-value", type=int, default=0, help="DWORD value")
    p.add_argument("--qword-value", type=int, default=0, help="QWORD value")
    p.add_argument("--reg-type", type=int, default=1, help="Registry type (default: 1=REG_SZ)")
    p.add_argument("--hostname", default="", help="Remote hostname")
    return p

async def run(args):
    byte_value = b""
    if args.byte_value_file:
        with open(args.byte_value_file, "rb") as f:
            byte_value = f.read()
    client = await get_client(args.config) if args.config else await get_client()
    if args.implant_type == "session":
        interactive = await interact_session(client, args.implant_id)
    else:
        interactive = await interact_beacon(client, args.implant_id)
    result = await interactive.registry_write(
        hive=args.hive, reg_path=args.path, key=args.key, hostname=args.hostname,
        string_value=args.string_value, byte_value=byte_value,
        dword_value=args.dword_value, qword_value=args.qword_value, reg_type=args.reg_type,
    )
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
