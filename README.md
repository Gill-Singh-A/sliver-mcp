# Sliver C2 MCP Server

MCP (Model Context Protocol) server providing full operator control of the [Sliver C2](https://github.com/BishopFox/sliver) framework. Enables AI models to interact with Sliver through 119 tools covering every operator capability.

## Features

- **Server Management** — version, operators, monitoring
- **Session & Beacon Management** — list, rename, kill, interact with sessions and beacons
- **Job/Listener Management** — mTLS, WireGuard, DNS, HTTP/HTTPS, stager listeners
- **Implant Generation** — generate, regenerate, manage builds and profiles
- **File System Operations** — ls, cd, pwd, mkdir, rm, mv, upload, download
- **Process Management** — ps, terminate, process dump, migrate
- **Command Execution** — execute, execute_assembly, sideload, spawn_dll, shellcode
- **Network** — ifconfig, netstat, ping, SSH commands, SOCKS proxy, port forwarding
- **Windows Operations** — registry, services, tokens, impersonation, DLL hijack, privilege escalation
- **Pivots** — start/stop pivot listeners, pivot graph
- **WireGuard** — port forwarding, SOCKS proxy, client config generation
- **Extensions** — register, call, list extensions on implants
- **Loot** — add, remove, list, retrieve loot
- **Websites** — manage hosted websites and content
- **Host Tracking** — hosts, IOCs

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**Note:** The `sliver-py` PyPI package may install without source files on some platforms (e.g., piwheels). If `import sliver` fails, install from the source tarball:

```bash
pip install --no-binary sliver-py sliver-py
```

If that still results in an empty install, manually copy the `sliver/` source directory into `venv/lib/pythonX.Y/site-packages/`.

## Configuration

Set `SLIVER_CONFIG` environment variable to the path of your Sliver operator config file:

```bash
export SLIVER_CONFIG=/path/to/operator.cfg
```

Or it defaults to `/home/kaptaan/C2/sliver/profiles/mcp_local_127.0.0.1.cfg`.

## Usage

### With Claude Code (CLI)

The quickest way is `claude mcp add`:

```bash
# Project-scoped (recommended — only available in this project)
claude mcp add sliver -s project -e SLIVER_CONFIG=/path/to/operator.cfg -- /path/to/sliver-mcp/venv/bin/python /path/to/sliver-mcp/sliver_mcp_server.py

# User-scoped (available in every project)
claude mcp add sliver -s user -e SLIVER_CONFIG=/path/to/operator.cfg -- /path/to/sliver-mcp/venv/bin/python /path/to/sliver-mcp/sliver_mcp_server.py

# Local-scoped (default — current directory only, not committed)
claude mcp add sliver -e SLIVER_CONFIG=/path/to/operator.cfg -- /path/to/sliver-mcp/venv/bin/python /path/to/sliver-mcp/sliver_mcp_server.py
```

Replace `/path/to/sliver-mcp` and `/path/to/operator.cfg` with your actual paths.

### With Claude Code (manual config)

Alternatively, add to `.claude/settings.json` (project) or `~/.claude/settings.json` (user):

```json
{
  "mcpServers": {
    "sliver": {
      "command": "/path/to/sliver-mcp/venv/bin/python",
      "args": ["/path/to/sliver-mcp/sliver_mcp_server.py"],
      "env": {
        "SLIVER_CONFIG": "/path/to/operator.cfg"
      }
    }
  }
}
```

### Standalone

```bash
source venv/bin/activate
python sliver_mcp_server.py
```

The server communicates over stdio using the MCP protocol.

## Beacon vs Session

Sliver has two implant modes:
- **Sessions** are interactive — commands execute immediately and return results.
- **Beacons** check in periodically — commands are queued as tasks and executed on the next check-in. For beacon commands, tools return a `task_queued` status. Use `list_beacon_tasks` and `get_beacon_task_content` to retrieve results.

Most implant interaction tools accept both `session` and `beacon` via the `implant_type` parameter.
