#!/usr/bin/env python3
"""Get information about a specific job."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(description="Get information about a specific job.")
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    p.add_argument("--job-id", required=True, type=int, help="Numeric job ID to query")
    return p

async def run(args):
    client = await get_client(args.config) if args.config else await get_client()
    job = await client.job_by_id(args.job_id)
    if job is None:
        print(json.dumps({"error": f"Job {args.job_id} not found"}))
        return
    print(json.dumps(_pb(job), indent=2))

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
