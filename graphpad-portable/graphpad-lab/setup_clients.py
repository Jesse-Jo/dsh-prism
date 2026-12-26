#!/usr/bin/env python3
"""Show ready-to-paste MCP settings for common AI clients, with this computer's paths.

    python setup_clients.py              # settings for all clients, and a self-test

Only prints text.  It changes no client's settings.  DeepSeek Harness needs no paths since 0.7.0: the plugin finds
Python and this folder by itself (graphpad-plugin/launch.mjs), so --write-dsh only says so.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = HERE / "graphpad_mcp.py"
PYTHON = sys.executable
DSH = HERE.parent / "graphpad-plugin" / "cordis.patch.yml"  # path-free since 0.7.0


def self_test() -> str:
    ask = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "setup", "version": "1"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "prism_status", "arguments": {}}},
    ]
    done = subprocess.run(
        [PYTHON, str(SERVER)], input="\n".join(map(json.dumps, ask)).encode() + b"\n", capture_output=True, timeout=60
    )
    answers = {m.get("id"): m for m in map(json.loads, done.stdout.decode("utf-8").splitlines())}
    if 3 not in answers:
        return "FAILED: " + done.stderr.decode("utf-8", "replace")[-800:]
    status = answers[3]["result"]
    text = status["content"][0]["text"]
    if status["isError"]:
        return "The server works, but: " + text
    info = json.loads(text)
    return f"OK: {len(answers[2]['result']['tools'])} tools, Prism {info['prism_executable']}"


def main() -> int:
    if sys.version_info < (3, 10):
        print(f"Python 3.10 or newer is needed; this is {sys.version.split()[0]}.")
        return 1
    entry = {"command": PYTHON, "args": [str(SERVER)]}
    servers = json.dumps({"mcpServers": {"graphpad": entry}}, indent=2)
    vscode = json.dumps({"servers": {"graphpad": {"type": "stdio", **entry}}}, indent=2)
    print(f"Self-test: {self_test()}\n")
    print(f'Claude Code:\n  claude mcp add graphpad --scope user -- "{PYTHON}" "{SERVER}"\n')
    print("Claude Desktop (claude_desktop_config.json), Cursor (~/.cursor/mcp.json), Windsurf, Cline,")
    print("Gemini CLI (~/.gemini/settings.json; add \"timeout\": 300000 beside \"args\"):")
    print(servers + "\n")
    print(f"VS Code / GitHub Copilot (.vscode/mcp.json):\n{vscode}\n")
    local = {"type": "local", "command": [PYTHON, str(SERVER)]}
    opencode = json.dumps({"mcp": {"servers": {"graphpad": local}}}, indent=2)
    opencode_old = json.dumps({"mcp": {"graphpad": {**local, "enabled": True, "timeout": 300000}}}, indent=2)
    print(f"OpenCode (~/.config/opencode/opencode.json, or opencode.json in the project):\n{opencode}\n")
    print(f"OpenCode, older versions that reject \"servers\":\n{opencode_old}\n")
    print("Codex CLI (~/.codex/config.toml):")
    print(f"[mcp_servers.graphpad]\ncommand = '{PYTHON}'\nargs = ['{SERVER}']\ntool_timeout_sec = 300\n")
    print(f'DeepSeek Harness (nothing to paste; the plugin finds Python and this folder itself):\n  dsh plugin add "{DSH.parent}"\n')
    print("Any other client: stdio transport, the command and argument above, tool timeout 300 s.")
    if "--write-dsh" in sys.argv[1:]:
        print("\n--write-dsh is no longer needed: the DSH plugin finds Python and this folder by itself. Nothing was written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
