#!/usr/bin/env python3
"""Generate Donut shellcode from a DLL (PE/MZ input required)."""

import argparse, asyncio, base64, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Generate Donut shellcode from a DLL. Input must be a valid PE/DLL binary.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--input", required=True, help="Path to input DLL/PE file")
    p.add_argument("--function", required=True, help="Function to call in the DLL")
    p.add_argument("--arguments", default="", help="Arguments to pass to the function")
    p.add_argument("--output", default=None, help="Save shellcode to this file (default: print base64)")
    return p

async def run(args):
    with open(args.input, "rb") as f:
        raw = f.read()
    if len(raw) < 64 or raw[:2] != b"MZ":
        print(json.dumps({"error": "InvalidPE", "message": "Input does not appear to be a valid PE/DLL (missing MZ header)."}), file=sys.stderr)
        sys.exit(1)
    client = await get_client(args.config) if args.config else await get_client()
    result = await client.shellcode(data=raw, function_name=args.function, arguments=args.arguments)
    d = _pb(result)
    if result.Data:
        if args.output:
            with open(args.output, "wb") as f:
                f.write(result.Data)
            d["Data"] = f"<saved to {args.output}, {len(result.Data)} bytes>"
        else:
            d["Data"] = base64.b64encode(result.Data).decode()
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
