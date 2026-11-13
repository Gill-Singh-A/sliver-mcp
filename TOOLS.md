# Sliver MCP — Standalone Tool Scripts

Each of the 121 MCP tools has a corresponding Python CLI script in `tools/`. Scripts connect directly to the Sliver server via `sliver-py` without going through the MCP layer.

## Quick Start

```bash
# Default config is read from SLIVER_CONFIG env var or:
#   /home/kaptaan/C2/sliver/profiles/bot-raspi-5_127.0.0.1.cfg

# Session tools
venv/bin/python3 tools/list_sessions.py
venv/bin/python3 tools/implant_execute.py \
    --implant-id 81dba6ab-70bb-4d27-b727-64524c8e9889 \
    --exe /usr/bin/id

# Beacon tools — operations queue a task; use --implant-type beacon
venv/bin/python3 tools/implant_ls.py \
    --implant-id <beacon-id> --implant-type beacon --path /tmp

# Override config
venv/bin/python3 tools/list_sessions.py --config /path/to/other.cfg
```

All scripts output JSON to stdout and errors to stderr (exit 1 on failure).  
Beacon operations that cannot complete synchronously output `{"status": "task_queued", ...}`.

---

## Shared Arguments

| Argument | Default | Description |
|---|---|---|
| `--config` | `SLIVER_CONFIG` env or default `.cfg` path | Path to operator config file |
| `--implant-id` | — | Session or beacon UUID |
| `--implant-type` | `session` | `session` or `beacon` |

---

## Server & Operator

| Script | Description | Key Args |
|---|---|---|
| `server_version.py` | Sliver server version info | — |
| `list_operators.py` | List connected operators | — |

---

## Sessions

| Script | Description | Key Args |
|---|---|---|
| `list_sessions.py` | List all active sessions | — |
| `get_session.py` | Get details of one session | `--session-id` |
| `rename_session.py` | Rename a session | `--session-id`, `--name` |
| `kill_session.py` | Kill a session (optionally force) | `--session-id`, `--force` |

---

## Beacons

| Script | Description | Key Args |
|---|---|---|
| `list_beacons.py` | List all beacons | — |
| `get_beacon.py` | Get details of one beacon | `--beacon-id` |
| `rename_beacon.py` | Rename a beacon | `--beacon-id`, `--name` |
| `kill_beacon.py` | Kill a beacon | `--beacon-id`, `--force` |
| `list_beacon_tasks.py` | List queued/completed tasks for a beacon | `--beacon-id` |
| `get_beacon_task_content.py` | Get result of a specific beacon task | `--beacon-id`, `--task-id` |
| `cancel_beacon_task.py` | Cancel a pending beacon task | `--beacon-id`, `--task-id` |

---

## Jobs

| Script | Description | Key Args |
|---|---|---|
| `list_jobs.py` | List active server jobs (listeners, etc.) | — |
| `get_job.py` | Get one job by ID | `--job-id` |
| `kill_job.py` | Kill a job | `--job-id` |

---

## Listeners

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `start_mtls_listener.py` | mTLS listener | `--host`, `--port` | — |
| `start_wg_listener.py` | WireGuard listener | `--port`, `--n-port`, `--key-port` | — |
| `start_dns_listener.py` | DNS C2 listener | `--domains` | Space-separated domains |
| `start_http_listener.py` | HTTP listener | `--host`, `--port`, `--website` | — |
| `start_https_listener.py` | HTTPS listener | `--host`, `--port`, `--website` | — |
| `start_tcp_stager_listener.py` | TCP stager | `--host`, `--port` | — |
| `start_http_stager_listener.py` | HTTP stager | `--host`, `--port` | — |
| `start_https_stager_listener.py` | HTTPS stager | `--host`, `--port` | — |

---

## Implant Generation

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `generate_implant.py` | Build a new implant | `--os`, `--arch`, `--format`, `--c2-url`, `--output` | Many optional flags |
| `regenerate_implant.py` | Rebuild an existing implant by name | `--implant-name`, `--output` | Outputs binary |
| `list_implant_builds.py` | List compiled implant builds | — | — |
| `delete_implant_build.py` | Delete an implant build | `--implant-name` | Pre-checks existence |
| `list_canaries.py` | List DNS canary domains | — | — |

---

## Implant Profiles

| Script | Description | Key Args |
|---|---|---|
| `list_implant_profiles.py` | List saved implant profiles | — |
| `delete_implant_profile.py` | Delete an implant profile | `--profile-name` |
| `save_implant_profile.py` | Save current config as a profile | `--profile-name`, `--os`, `--arch`, `--format`, `--c2-url` |

---

## WireGuard Utilities

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `generate_wg_client_config.py` | Generate a WG client config | `--output` | Server-level, no implant needed |
| `generate_unique_wg_ip.py` | Allocate a unique WG IP | — | Server-level |
| `wg_start_port_forward.py` | Start WG port forward | `--implant-id`, `--local-port`, `--remote-address` | WG transport only |
| `wg_stop_port_forward.py` | Stop WG port forward | `--implant-id`, `--forwarder-id` | WG transport only |
| `wg_list_forwarders.py` | List WG TCP forwarders | `--implant-id` | WG transport only |
| `wg_start_socks.py` | Start WG SOCKS proxy | `--implant-id`, `--port` | WG transport only |
| `wg_stop_socks.py` | Stop WG SOCKS proxy | `--implant-id`, `--socks-id` | WG transport only |
| `wg_list_socks_servers.py` | List WG SOCKS servers | `--implant-id` | WG transport only |

---

## Shellcode & Stager Generation

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `generate_msf_stager.py` | Generate a Metasploit stager | `--arch`, `--format`, `--lhost`, `--lport`, `--output` | — |
| `generate_shellcode.py` | Generate shellcode from an implant | `--implant-name`, `--arch`, `--encoder`, `--output` | Validates MZ header; use `--pe-file` for custom PE |
| `get_compiler_info.py` | Get compiler capabilities | — | — |
| `list_shellcode_encoders.py` | List available shellcode encoders | — | — |

---

## Websites (C2 Redirectors)

| Script | Description | Key Args |
|---|---|---|
| `list_websites.py` | List all websites | — |
| `get_website.py` | Get a website by name | `--name` |
| `remove_website.py` | Remove a website | `--name` |
| `add_website_content.py` | Add content to a website | `--name`, `--path`, `--content-type`, `--file` |
| `update_website_content.py` | Update website content | `--name`, `--path`, `--content-type`, `--file` |
| `remove_website_content.py` | Remove content from a website | `--name`, `--path` |

---

## Hosts & IOCs

| Script | Description | Key Args |
|---|---|---|
| `list_hosts.py` | List known hosts | — |
| `get_host.py` | Get a host by ID | `--host-id` |
| `remove_host.py` | Remove a host record | `--host-id` |
| `remove_host_ioc.py` | Remove an IOC from a host | `--host-id`, `--ioc-id` |

---

## Loot

| Script | Description | Key Args |
|---|---|---|
| `list_loot.py` | List all loot | — |
| `add_loot.py` | Add a loot item | `--name`, `--type`, `--file` |
| `remove_loot.py` | Remove a loot item | `--loot-id` |
| `get_loot_content.py` | Get loot item content | `--loot-id`, `--output` |

---

## Monitoring

| Script | Description | Key Args |
|---|---|---|
| `monitor_start.py` | Start the C2 event monitor | — |
| `monitor_stop.py` | Stop the C2 event monitor | — |

---

## File System (Implant)

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `implant_ls.py` | List directory | `--implant-id`, `--path` | — |
| `implant_cd.py` | Change directory | `--implant-id`, `--path` | — |
| `implant_pwd.py` | Print working directory | `--implant-id` | — |
| `implant_mkdir.py` | Create directory | `--implant-id`, `--path` | — |
| `implant_rm.py` | Remove file/dir | `--implant-id`, `--path`, `--recursive`, `--force` | — |
| `implant_mv.py` | Move/rename file | `--implant-id`, `--src`, `--dst` | — |
| `implant_download.py` | Download file from implant | `--implant-id`, `--remote-path`, `--output` | Outputs binary |
| `implant_upload.py` | Upload file to implant | `--implant-id`, `--local-path`, `--remote-path` | Auto-chunks files >768KB |

---

## Processes (Implant)

| Script | Description | Key Args |
|---|---|---|
| `implant_ps.py` | List processes | `--implant-id` |
| `implant_terminate.py` | Terminate a process | `--implant-id`, `--pid` |
| `implant_process_dump.py` | Dump a process | `--implant-id`, `--pid`, `--output` |

---

## Network (Implant)

| Script | Description | Key Args |
|---|---|---|
| `implant_ifconfig.py` | Network interface info | `--implant-id` |
| `implant_netstat.py` | Network connections | `--implant-id` |
| `implant_ping.py` | C2 round-trip ping (not ICMP) | `--implant-id` |

---

## Execution (Implant)

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `implant_execute.py` | Execute a command | `--implant-id`, `--exe`, `--args` | Captures stdout/stderr |
| `implant_execute_windows.py` | Execute via Windows API | `--implant-id`, `--path`, `--args`, `--use-token`, `--ppid` | Windows only |
| `implant_execute_shellcode.py` | Inject shellcode | `--implant-id`, `--shellcode-file`, `--pid` | — |
| `implant_execute_assembly.py` | Execute .NET assembly | `--implant-id`, `--assembly-file`, `--args` | — |
| `implant_sideload.py` | Sideload a shared library | `--implant-id`, `--lib-file`, `--entry-point` | — |
| `implant_spawn_dll.py` | Spawn process from DLL | `--implant-id`, `--dll-file`, `--entry-point` | — |
| `implant_msf.py` | Execute MSF payload | `--implant-id`, `--payload`, `--lhost`, `--lport` | — |
| `implant_msf_remote.py` | Execute MSF payload on remote PID | `--implant-id`, `--payload`, `--lhost`, `--lport`, `--pid` | — |
| `implant_migrate.py` | Migrate implant to another PID | `--implant-id`, `--pid` | — |
| `implant_run_as.py` | Run command as another user | `--implant-id`, `--username`, `--process`, `--args` | — |
| `implant_run_ssh_command.py` | Run SSH command via implant | `--implant-id`, `--hostname`, `--command`, `--username` | Proxy through implant |

---

## Privileges (Implant)

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `implant_impersonate.py` | Impersonate a user token | `--implant-id`, `--username` | Windows only |
| `implant_revert_to_self.py` | Revert impersonation | `--implant-id` | Windows only |
| `implant_make_token.py` | Create a logon token | `--implant-id`, `--username`, `--password`, `--domain` | Windows only |
| `implant_get_system.py` | Escalate to SYSTEM | `--implant-id` | Windows only |
| `implant_get_privs.py` | List current privileges | `--implant-id` | Windows only |
| `implant_current_token_owner.py` | Get current token owner | `--implant-id` | — |

---

## Environment (Implant)

| Script | Description | Key Args |
|---|---|---|
| `implant_get_env.py` | Get environment variables | `--implant-id`, `--name` (optional) |
| `implant_set_env.py` | Set an environment variable | `--implant-id`, `--name`, `--value` |
| `implant_unset_env.py` | Unset an environment variable | `--implant-id`, `--name` |

---

## Screenshot (Implant)

| Script | Description | Key Args |
|---|---|---|
| `implant_screenshot.py` | Capture screen | `--implant-id`, `--output` (optional) |

---

## Registry (Implant, Windows)

All registry tools work on Windows targets only.

| Script | Description | Key Args |
|---|---|---|
| `implant_registry_read.py` | Read a registry value | `--implant-id`, `--hive`, `--path`, `--key` |
| `implant_registry_write.py` | Write a registry value | `--implant-id`, `--hive`, `--path`, `--key`, `--value`, `--type` |
| `implant_registry_create_key.py` | Create a registry key | `--implant-id`, `--hive`, `--path` |
| `implant_registry_delete_key.py` | Delete a registry key | `--implant-id`, `--hive`, `--path` |
| `implant_registry_list_subkeys.py` | List subkeys | `--implant-id`, `--hive`, `--path` |
| `implant_registry_list_values.py` | List values in a key | `--implant-id`, `--hive`, `--path` |

---

## Extensions (BOF/COFF, Implant)

| Script | Description | Key Args |
|---|---|---|
| `implant_register_extension.py` | Register a BOF/extension | `--implant-id`, `--name`, `--data-file`, `--os`, `--init` |
| `implant_call_extension.py` | Call a registered extension | `--implant-id`, `--name`, `--export`, `--args-file`, `--output` |
| `implant_list_extensions.py` | List registered extensions | `--implant-id` |

---

## Windows Services (Session)

Session-only; require Windows target.

| Script | Description | Key Args |
|---|---|---|
| `session_start_service.py` | Start a Windows service | `--session-id`, `--name`, `--description`, `--exe-path`, `--hostname` |
| `session_stop_service.py` | Stop a Windows service | `--session-id`, `--name`, `--hostname` |
| `session_remove_service.py` | Remove a Windows service | `--session-id`, `--name`, `--hostname` |

---

## Backdoor & DLL Hijack (Session)

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `session_backdoor.py` | Inject persistent backdoor | `--session-id`, `--remote-path`, `--profile-name` | — |
| `implant_hijack_dll.py` | Perform a DLL hijack | `--implant-id`, `--reference-dll-path`, `--target-location`, `--profile-name` | Windows only |

---

## Reconfigure (Implant)

| Script | Description | Key Args |
|---|---|---|
| `implant_reconfigure.py` | Change reconnect/beacon intervals | `--implant-id`, `--reconnect-interval`, `--beacon-interval`, `--beacon-jitter` |

---

## Pivots

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `pivot_graph.py` | Server-wide pivot topology | — | Server-level (no implant) |
| `start_pivot_listener.py` | Start pivot listener on session | `--session-id`, `--protocol`, `--bind-address` | Session only |
| `stop_pivot_listener.py` | Stop a pivot listener | `--session-id`, `--pivot-id` | Session only |
| `session_pivot_listeners.py` | List pivot listeners on a session | `--session-id` | Session only |

---

## Reverse Port Forwarding (Implant)

| Script | Description | Key Args |
|---|---|---|
| `start_rport_fwd_listener.py` | Start a reverse port forward listener | `--implant-id`, `--bind-address`, `--bind-port`, `--forward-address`, `--forward-port` |
| `list_rport_fwd_listeners.py` | List active rport-fwd listeners | `--implant-id` |
| `stop_rport_fwd_listener.py` | Stop a rport-fwd listener | `--implant-id`, `--listener-id` |

---

## SOCKS Proxy (Session)

| Script | Description | Key Args | Notes |
|---|---|---|---|
| `create_socks_proxy.py` | Create SOCKS5 proxy on session | `--session-id` | Session only |
| `close_socks_proxy.py` | Close a SOCKS5 proxy tunnel | `--session-id`, `--tunnel-id` | Session only |

---

## Beacon ↔ Session Upgrade

| Script | Description | Key Args |
|---|---|---|
| `open_session_from_beacon.py` | Upgrade beacon to interactive session | `--beacon-id`, `--delay` |
| `close_interactive_session.py` | Close session (downgrade back to beacon) | `--session-id` |

---

## Notes

### Beacon behaviour
Beacon operations queue a task on the Sliver server. The result is delivered at next check-in. All beacon-capable scripts detect this and output:
```json
{"status": "task_queued", "note": "Beacon task queued."}
```
Use `list_beacon_tasks.py` / `get_beacon_task_content.py` to retrieve results.

### WireGuard tools
`wg_*.py` require the implant to use WireGuard transport. Non-WG implants will produce an error immediately.

### Windows-only tools
Registry, services, impersonation, and privilege tools call Windows-specific APIs. On Linux/macOS targets they return `UNIMPLEMENTED`. This is expected and not a script bug.

### Binary output
Scripts that return binary data (`implant_download.py`, `implant_screenshot.py`, `implant_process_dump.py`, `generate_implant.py`, `generate_shellcode.py`, `generate_msf_stager.py`, `get_loot_content.py`) accept `--output FILE`. Without `--output`, binary data is base64-encoded in JSON.

### Large file uploads
`implant_upload.py` automatically splits files larger than 768 KB into chunks, uploads them to `/tmp/.xfr_<tag>_N`, then reassembles and cleans up on the target.
