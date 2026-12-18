"""Run the gateway with a prebuilt BIM image, no sibling Toolkit and no other cases."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from check_unified import CHECKS, Client, ROOT, gateway, require


async def check(root):
    for name in ("tools/unified_mcp.py", "cases/bim-footprints/compose.yaml"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, root / name)
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(root / "tools/unified_mcp.py")]
    full = os.environ.copy()
    full.pop("URBAN_MCP_MODULES", None)
    scoped = dict(full, URBAN_MCP_MODULES="bim")
    missing = dict(scoped, URBAN_MCP_DOCKER_CONTEXT="urban-mcp-missing-test-context")

    def run(*args, env=scoped, success=True):
        result = subprocess.run([*cmd, *args], env=env, cwd=root, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=180)
        require(result.returncode == (0 if success else 1), f"Unexpected exit for {args}")
        return result.stdout

    strict = json.loads(run("doctor", "--json", env=full, success=False))
    require("toolkit.checkout" in {c["id"] for c in strict["checks"] if not c["ok"]},
            "Expected the full profile to require Toolkit")
    run("refresh", env=dict(full, URBAN_MCP_DOCKER_CONTEXT=missing["URBAN_MCP_DOCKER_CONTEXT"]), success=False)
    require(not (root / ".urban-mcp/unified/catalog.json").exists(), "Partial full catalog published")
    run("refresh")
    path = root / ".urban-mcp/unified/profiles/bim.json"
    saved = path.read_bytes()
    request = gateway.encode({"name": "urban_catalog", "arguments": {"module": "bim"}})
    reply = subprocess.check_output([*cmd, "call"], input=request, cwd=root, env=scoped, timeout=30)
    index = json.loads(reply)["structuredContent"]
    require(index["tool_count"] == len(set(index["modules"]["bim"]["tools"])) + 1, "Unexpected one-shot catalog")
    failed = json.loads(run("doctor", "--json", env=missing, success=False))
    require(failed["modules"]["bim"] == "unavailable", "Missing context should block BIM")
    run("refresh", env=missing, success=False)
    require(path.read_bytes() == saved, "Failed refresh replaced the working catalog")
    run("serve", env=full, success=False)
    ready = json.loads(run("doctor", "--json"))
    require(ready["modules"]["bim"] == "available" and ready["modules"]["registry"] == "unconfigured",
            "Unexpected module state")

    proc = await asyncio.create_subprocess_exec(*cmd, "serve", cwd=root, env=scoped,
                                                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    try:
        client = Client(proc, root)
        await client.rpc("initialize", protocolVersion=gateway.VERSION,
                         clientInfo={"name": "profile-check", "version": "1"}, capabilities={})
        await client.rpc("notifications/initialized")
        listing = (await client.rpc("tools/list"))["tools"]
        require({t["name"] for t in listing} == {"urban_catalog", "bim_slab_inventory", "bim_slab_plan",
                                               "bim_level_overlap", "bim_plan_dxf"}, "Unexpected tool list")
        index = await client("urban_catalog", query="slab")
        require(list(index["modules"]) == ["bim"] and index["match_count"] > 0, "Unexpected module list")
        require("registry" in index["unavailable_modules"] and all(row["module"] == "bim"
                for row in index["operations"]), "Unavailable operations listed")
        require(len((await client("bim_slab_inventory"))["slabs"]) == 15, "Expected 15 IFC slabs")
    finally:
        proc.stdin.close()
        await asyncio.wait_for(proc.wait(), 30)
    require(proc.returncode == 0, "Gateway exited with an error")
    print("Passed strict startup, BIM discovery, missing context recovery and 15-slab stdio inventory.")


if __name__ == "__main__":
    CHECKS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CHECKS, prefix="profile ") as folder:
        asyncio.run(check(Path(folder) / "urban-mcp"))
