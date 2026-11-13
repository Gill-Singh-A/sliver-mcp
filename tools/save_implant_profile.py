#!/usr/bin/env python3
"""Save an implant configuration profile."""

import argparse, asyncio, json, os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "venv", "lib", "python3.13", "site-packages"))
from google.protobuf.json_format import MessageToDict, ParseDict
from tools._client import get_client

def _pb(pb):
    return {} if pb is None else MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)

def build_parser():
    p = argparse.ArgumentParser(
        description="Save an implant configuration profile.",
        epilog='JSON must contain "Name" and "Config" (ImplantConfig object) fields.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--config", default=None, help="Path to Sliver operator config file")
    cfg = p.add_mutually_exclusive_group(required=True)
    cfg.add_argument("--profile-json", help="Profile as inline JSON string")
    cfg.add_argument("--profile-file", help="Path to JSON file containing profile")
    return p

async def run(args):
    from sliver.protobuf import client_pb2
    if args.profile_json:
        profile_dict = json.loads(args.profile_json)
    else:
        with open(args.profile_file) as f:
            profile_dict = json.load(f)
    profile = ParseDict(profile_dict, client_pb2.ImplantProfile())
    client = await get_client(args.config) if args.config else await get_client()
    result = await client.save_implant_profile(profile)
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
