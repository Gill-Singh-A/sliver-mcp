#!/usr/bin/env python3
"""Add loot to the server."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(
        description="Add loot to the server.",
        epilog="loot-type: 1=LOOT_FILE 2=LOOT_CREDENTIAL\ncredential-type: 0=NO_CREDENTIAL 1=USER_PASSWORD 2=API_KEY 3=FILE\nfile-type: 0=NO_FILE 1=BINARY 2=TEXT",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--name", required=True, help="Loot name")
    p.add_argument("--loot-type", type=int, default=1, help="Loot type (default: 1=LOOT_FILE)")
    p.add_argument("--credential-type", type=int, default=0, help="Credential type (default: 0)")
    p.add_argument("--file-type", type=int, default=0, help="File type (default: 0)")
    p.add_argument("--file-name", default="", help="File name for file loot")
    p.add_argument("--file", default=None, help="Path to local file with loot data")
    return p

async def run(args):
    from sliver.protobuf import client_pb2
    loot = client_pb2.Loot(
        Name=args.name, Type=args.loot_type,
        CredentialType=args.credential_type, FileType=args.file_type,
    )
    if args.file_name:
        loot.File.Name = args.file_name
    if args.file:
        with open(args.file, "rb") as f:
            loot.File.Data = f.read()
    client = await get_client(args.config) if args.config else await get_client()
    result = await client._stub.LootAdd(loot)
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
