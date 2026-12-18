# Implant Operations — REST API

A Python web server that exposes all 121 implant operation tools as RESTful HTTP endpoints. JSON in, JSON out. No frontend — API only.

## Quick Start

```bash
# Install dependency
venv/bin/pip install aiohttp

# Run (default: 127.0.0.1:8443)
venv/bin/python3 sliver_web_api.py

# Custom bind / config
venv/bin/python3 sliver_web_api.py --host 0.0.0.0 --port 9090 --config /path/to/operator.cfg

# Environment variable for config (fallback)
export OPERATOR_CONFIG=/path/to/operator.cfg
venv/bin/python3 sliver_web_api.py
```

## Conventions

| Convention | Detail |
|---|---|
| Content-Type | `application/json` for all requests and responses |
| Implant type | Implant-scoped endpoints (`/api/implant/{id}/...`) accept `?type=session\|beacon` (default: `session`) |
| Binary data | Base64-encoded in JSON fields suffixed `_b64` (e.g. `data_b64`, `assembly_b64`) |
| Errors | `{"error": "message"}` with HTTP 400/404/500 |
| Beacon tasks | Beacon operations return `{"status": "task_queued"}` — poll `GET /api/beacons/{id}/tasks` for results |

## Self-Describing Endpoints

| Endpoint | Description |
|---|---|
| `GET /` or `GET /api` | Lists all registered routes with methods |
| `GET /api/docs` | Full API documentation — every endpoint, its method, path, and expected request body/query parameters |

## API Reference

### Server

| Method | Path | Description |
|---|---|---|
| GET | `/api/server/version` | Server version info |
| GET | `/api/server/operators` | List connected operators |

### Sessions

| Method | Path | Description | Body |
|---|---|---|---|
| GET | `/api/sessions` | List all active sessions | — |
| GET | `/api/sessions/{id}` | Get session details | — |
| PUT | `/api/sessions/{id}/name` | Rename session | `{"name": "..."}` |
| DELETE | `/api/sessions/{id}` | Kill session | `{"force": false}` |
| DELETE | `/api/sessions/{id}/interactive` | Close interactive session | — |

### Session-Only Operations

> These require a session ID (not beacon). Windows services return UNIMPLEMENTED on non-Windows targets.

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `/api/sessions/{id}/services/start` | Start Windows service | `{"name", "description", "exe", "hostname?", "arguments?"}` |
| POST | `/api/sessions/{id}/services/stop` | Stop Windows service | `{"name", "hostname?"}` |
| POST | `/api/sessions/{id}/services/remove` | Remove Windows service | `{"name", "hostname?"}` |
| POST | `/api/sessions/{id}/backdoor` | Backdoor a binary | `{"remote_path", "profile_name"}` |
| POST | `/api/sessions/{id}/socks/create` | Create SOCKS5 proxy | — |
| POST | `/api/sessions/{id}/socks/close` | Close SOCKS5 proxy | `{"tunnel_id": int}` |

### Beacons

| Method | Path | Description | Body |
|---|---|---|---|
| GET | `/api/beacons` | List all beacons | — |
| GET | `/api/beacons/{id}` | Get beacon details | — |
| PUT | `/api/beacons/{id}/name` | Rename beacon | `{"name": "..."}` |
| DELETE | `/api/beacons/{id}` | Kill beacon | — |
| GET | `/api/beacons/{id}/tasks` | List beacon tasks | — |
| GET | `/api/beacons/{id}/tasks/{task_id}` | Get task result | — |
| DELETE | `/api/beacons/{id}/tasks/{task_id}` | Cancel pending task | — |
| POST | `/api/beacons/{id}/open-session` | Upgrade to interactive session | `{"delay": 0}` |

### Jobs

| Method | Path | Description |
|---|---|---|
| GET | `/api/jobs` | List active jobs |
| GET | `/api/jobs/{id}` | Get job details |
| DELETE | `/api/jobs/{id}` | Kill a job |

### Listeners

| Method | Path | Description | Key Body Fields |
|---|---|---|---|
| POST | `/api/listeners/mtls` | mTLS listener | `host`, `port`, `persistent` |
| POST | `/api/listeners/wg` | WireGuard listener | `tun_ip` (required), `port`, `n_port`, `key_port` |
| POST | `/api/listeners/dns` | DNS listener | `domains` (required), `host`, `port`, `canaries` |
| POST | `/api/listeners/http` | HTTP listener | `host`, `port`, `website`, `domain` |
| POST | `/api/listeners/https` | HTTPS listener | `host`, `port`, `website`, `domain`, `acme` |
| POST | `/api/listeners/stager/tcp` | TCP stager | `host`, `port`, `data_b64` |
| POST | `/api/listeners/stager/http` | HTTP stager | `host`, `port`, `data_b64` |
| POST | `/api/listeners/stager/https` | HTTPS stager | `host`, `port`, `data_b64`, `acme` |

### Implant Generation & Builds

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `/api/implants/generate` | Generate implant binary | `{"config": {ImplantConfig}}` |
| POST | `/api/implants/regenerate` | Regenerate by name | `{"implant_name": "..."}` |
| GET | `/api/implants/builds` | List all builds | — |
| DELETE | `/api/implants/builds/{name}` | Delete a build | — |
| GET | `/api/implants/canaries` | List DNS canaries | — |

### Profiles

| Method | Path | Description | Body |
|---|---|---|---|
| GET | `/api/profiles` | List profiles | — |
| POST | `/api/profiles` | Save profile | `{"Name", "Config": {ImplantConfig}}` |
| DELETE | `/api/profiles/{name}` | Delete profile | — |

### WireGuard (Server-Level)

| Method | Path | Description |
|---|---|---|
| GET | `/api/wireguard/config` | Generate WG client config |
| GET | `/api/wireguard/ip` | Allocate unique WG IP |

### Shellcode & Stagers

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `/api/shellcode/msf-stager` | Generate MSF stager | `arch`, `format`, `host`, `port`, `os_target`, `protocol` |
| POST | `/api/shellcode/generate` | Generate shellcode from PE/DLL | `data_b64`, `function_name`, `arguments` |
| GET | `/api/shellcode/compiler` | Compiler capabilities | — |
| GET | `/api/shellcode/encoders` | List encoders | — |

### Websites

| Method | Path | Description | Body |
|---|---|---|---|
| GET | `/api/websites` | List websites | — |
| GET | `/api/websites/{name}` | Get website | — |
| DELETE | `/api/websites/{name}` | Remove website | — |
| POST | `/api/websites/{name}/content` | Add content | `web_path`, `content_type`, `content_b64` |
| PUT | `/api/websites/{name}/content` | Update content | `web_path`, `content_type`, `content_b64` |
| DELETE | `/api/websites/{name}/content` | Remove content | `{"paths": [...]}` |

### Hosts & IOCs

| Method | Path | Description |
|---|---|---|
| GET | `/api/hosts` | List tracked hosts |
| GET | `/api/hosts/{id}` | Get host with IOCs |
| DELETE | `/api/hosts/{id}` | Remove host |
| DELETE | `/api/hosts/{id}/iocs/{ioc_id}` | Remove IOC |

### Loot

| Method | Path | Description | Body |
|---|---|---|---|
| GET | `/api/loot` | List all loot | — |
| POST | `/api/loot` | Add loot | `name`, `loot_type`, `file_name`, `data_b64` |
| DELETE | `/api/loot/{id}` | Remove loot | — |
| GET | `/api/loot/{id}/content` | Get loot content | — |

### Monitoring

| Method | Path | Description |
|---|---|---|
| POST | `/api/monitor/start` | Start threat monitoring |
| POST | `/api/monitor/stop` | Stop monitoring |

### Pivots (Server-Level)

| Method | Path | Description |
|---|---|---|
| GET | `/api/pivots/graph` | Pivot connection topology |

---

## Implant-Scoped Endpoints

All endpoints below are under `/api/implant/{id}/...` and accept `?type=session|beacon` (default: `session`).

### File System

| Method | Path | Description | Body / Query |
|---|---|---|---|
| GET | `.../ls` | List directory | `?path=.` |
| POST | `.../cd` | Change directory | `{"path": "..."}` |
| GET | `.../pwd` | Working directory | — |
| POST | `.../mkdir` | Create directory | `{"path": "..."}` |
| POST | `.../rm` | Remove file/dir | `{"path", "recursive", "force"}` |
| POST | `.../mv` | Move/rename | `{"src", "dst"}` |
| POST | `.../download` | Download (base64) | `{"remote_path", "recurse"}` |
| POST | `.../upload` | Upload (auto-chunks) | `{"remote_path", "data_b64", "overwrite", "chunk_size"}` |

### Processes

| Method | Path | Description | Body |
|---|---|---|---|
| GET | `.../ps` | List processes | — |
| POST | `.../terminate` | Kill process | `{"pid", "force"}` |
| POST | `.../process-dump` | Dump process memory | `{"pid"}` |

### Network

| Method | Path | Description | Query |
|---|---|---|---|
| GET | `.../ifconfig` | Network interfaces | — |
| GET | `.../netstat` | Connections | `?tcp=true&udp=true&listening=true` |
| GET | `.../ping` | C2 round-trip ping | — |

### Execution

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../execute` | Run command | `{"exe", "args", "output"}` |
| POST | `.../execute-windows` | Windows API execute | `{"exe", "args", "use_token", "ppid"}` |
| POST | `.../execute-shellcode` | Inject shellcode | `{"data_b64", "rwx", "pid", "encoder"}` |
| POST | `.../execute-assembly` | .NET assembly | `{"assembly_b64", "arguments", "process", "is_dll", "arch"}` |
| POST | `.../sideload` | Sideload shared lib | `{"data_b64", "process_name", "entry_point"}` |
| POST | `.../spawn-dll` | Spawn DLL (Windows) | `{"data_b64", "process_name", "entry_point"}` |
| POST | `.../msf` | MSF payload | `{"payload", "lhost", "lport"}` |
| POST | `.../msf-remote` | MSF in remote PID | `{"payload", "lhost", "lport", "pid"}` |
| POST | `.../migrate` | Migrate process (Windows) | `{"pid", "config"}` |
| POST | `.../run-as` | Run as another user | `{"username", "process_name", "args"}` |
| POST | `.../ssh` | SSH command via implant | `{"hostname", "port", "command", "username", "password"}` |

### Privileges (Windows)

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../impersonate` | Impersonate user token | `{"username"}` |
| POST | `.../revert-to-self` | Revert impersonation | — |
| POST | `.../make-token` | Create logon token | `{"username", "password", "domain"}` |
| POST | `.../get-system` | Escalate to SYSTEM | `{"hosting_process", "config"}` |
| GET | `.../privs` | List token privileges | — |
| GET | `.../token-owner` | Current token owner | — |

### Environment

| Method | Path | Description | Body / Query |
|---|---|---|---|
| GET | `.../env` | Get env vars | `?name=` (empty=all) |
| POST | `.../env` | Set env var | `{"key", "value"}` |
| DELETE | `.../env` | Unset env var | `{"key"}` |

### Screenshot

| Method | Path | Description |
|---|---|---|
| GET | `.../screenshot` | Capture screen (base64 PNG) |

### Registry (Windows)

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../registry/read` | Read value | `{"hive", "reg_path", "key"}` |
| POST | `.../registry/write` | Write value | `{"hive", "reg_path", "key", "string_value", "reg_type"}` |
| POST | `.../registry/create-key` | Create key | `{"hive", "reg_path", "key"}` |
| POST | `.../registry/delete-key` | Delete key | `{"hive", "reg_path", "key"}` |
| POST | `.../registry/subkeys` | List subkeys | `{"hive", "reg_path"}` |
| POST | `.../registry/values` | List values | `{"hive", "reg_path"}` |

### Extensions (BOF/COFF)

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../extensions/register` | Register extension | `{"name", "data_b64", "os_target"}` |
| POST | `.../extensions/call` | Call extension | `{"name", "export", "args_b64"}` |
| GET | `.../extensions` | List extensions | — |

### Reconfigure

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../reconfigure` | Change intervals | `{"reconnect_interval", "beacon_interval", "beacon_jitter"}` |

### Pivots

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../pivot/start` | Start pivot listener | `{"pivot_type", "bind_address"}` |
| POST | `.../pivot/stop` | Stop pivot listener | `{"pivot_id"}` |
| GET | `.../pivot/listeners` | List pivot listeners | — |

### Reverse Port Forwarding

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../rportfwd/start` | Start reverse port fwd | `{"bind_address", "bind_port", "forward_address", "forward_port"}` |
| GET | `.../rportfwd/list` | List reverse port fwds | — |
| POST | `.../rportfwd/stop` | Stop reverse port fwd | `{"listener_id"}` |

### WireGuard (requires WG transport)

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../wg/port-forward/start` | Start WG port fwd | `{"local_port", "remote_address"}` |
| POST | `.../wg/port-forward/stop` | Stop WG port fwd | `{"forwarder_id"}` |
| GET | `.../wg/forwarders` | List WG forwarders | — |
| POST | `.../wg/socks/start` | Start WG SOCKS | `{"port"}` |
| POST | `.../wg/socks/stop` | Stop WG SOCKS | `{"socks_id"}` |
| GET | `.../wg/socks-servers` | List WG SOCKS servers | — |

### DLL Hijack (Windows)

| Method | Path | Description | Body |
|---|---|---|---|
| POST | `.../hijack-dll` | Plant hijacked DLL | `{"reference_dll_path", "target_path", "profile_name"}` |

---

## Usage Examples

```bash
# List sessions
curl http://127.0.0.1:8443/api/sessions

# Execute command on a session
curl -X POST http://127.0.0.1:8443/api/implant/SESSION_UUID/execute \
  -H 'Content-Type: application/json' \
  -d '{"exe": "/usr/bin/id"}'

# List directory on a beacon
curl 'http://127.0.0.1:8443/api/implant/BEACON_UUID/ls?type=beacon&path=/tmp'

# Start mTLS listener
curl -X POST http://127.0.0.1:8443/api/listeners/mtls \
  -H 'Content-Type: application/json' \
  -d '{"host": "0.0.0.0", "port": 8888}'

# Upload a file
curl -X POST http://127.0.0.1:8443/api/implant/SESSION_UUID/upload \
  -H 'Content-Type: application/json' \
  -d '{"remote_path": "/tmp/payload", "data_b64": "BASE64_DATA_HERE"}'

# Get API documentation
curl http://127.0.0.1:8443/api/docs
```
