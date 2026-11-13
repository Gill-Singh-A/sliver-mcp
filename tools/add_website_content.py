#!/usr/bin/env python3
"""Add content to a website (website must already exist on the server)."""

import argparse, asyncio, base64, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Add content to a website (website must exist on server).")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--name", required=True, help="Website name (must already exist)")
    p.add_argument("--web-path", required=True, help="URL path to bind content to (e.g. /index.html)")
    p.add_argument("--content-type", required=True, help="HTTP Content-Type (e.g. text/html)")
    p.add_argument("--file", required=True, help="Path to local file with content to serve")
    return p

async def run(args):
    with open(args.file, "rb") as f:
        content = f.read()
    client = await get_client(args.config) if args.config else await get_client()
    result = await client.add_website_content(
        name=args.name, web_path=args.web_path,
        content_type=args.content_type, content=content,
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
