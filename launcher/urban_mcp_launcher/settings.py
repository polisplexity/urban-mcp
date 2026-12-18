"""Generate client snippets in memory. No client files or credentials are needed."""
import json
import os
from pathlib import Path
import tomllib


def checked_path(path):
    value = str(path)
    if not value.isprintable():
        raise ValueError("Use a printable path without control characters.")
    return value


def launcher_path(argv0):
    # pip's Windows console wrapper can strip the .exe suffix from argv[0].
    path = Path(argv0).absolute()
    if os.name == "nt" and path.name.lower() == "urban-mcp":
        path = path.with_suffix(".exe")
    expected = "urban-mcp.exe" if os.name == "nt" else "urban-mcp"
    if os.path.normcase(path.name) != expected or not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError("Run setup with the installed urban-mcp executable.")
    return checked_path(path)


def render(client, argv0, runtime=None, modules=None, projects_root=None, project_sumo=False, project_swmm=False):
    args = ["--runtime", checked_path(runtime)] if runtime is not None else []
    if projects_root is not None:
        args.extend(["--projects-root", checked_path(projects_root)])
    if project_sumo:
        args.append("--project-sumo")
    if project_swmm:
        args.append("--project-swmm")
    entry = {"command": launcher_path(argv0), "args": [*args, "serve"]}
    if client == "codex":
        entry.update(startup_timeout_sec=60, tool_timeout_sec=600)
    if modules:
        entry["env"] = {"URBAN_MCP_MODULES": ",".join(modules)}
    if client == "json":
        expected = {"mcpServers": {"urban_mcp": entry}}
        text = json.dumps(expected, indent=2, ensure_ascii=False) + "\n"
        parsed = json.loads(text)
    elif client == "codex":
        expected = {"mcp_servers": {"urban_mcp": entry}}
        lines = ["[mcp_servers.urban_mcp]"]
        # For printable strings, JSON quoting also produces TOML basic strings.
        for key, value in entry.items():
            if key != "env":
                lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
        if modules:
            lines.extend(["[mcp_servers.urban_mcp.env]",
                          "URBAN_MCP_MODULES = " + json.dumps(entry["env"]["URBAN_MCP_MODULES"])])
        text = "\n".join(lines) + "\n"
        parsed = tomllib.loads(text)
    else:
        raise ValueError("Unknown client format.")
    if parsed != expected:
        raise ValueError("Client settings failed round-trip validation.")
    return text
