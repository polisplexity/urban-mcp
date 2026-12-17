"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import os
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import models
from .mesh import check
from hashlib import sha256


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_city", "serve"]
    # The SDK's default child environment omits numerical kernel settings.
    numeric = {name: os.environ[name] for name in
               ("OPENBLAS_CORETYPE", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")}
    params = StdioServerParameters(command=sys.executable, args=args, env=numeric)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"city_model_compare", "city_model_surfaces", "city_model_obj", "city_mesh_check"}
            require({t.name for t in tools} == names, "Unexpected tool surface")
            require(all(t.annotations.readOnlyHint and t.annotations.openWorldHint is False
                        for t in tools), "Check read-only annotations")
            require(not (await client.list_resources()).resources and not (await client.list_prompts()).prompts,
                    "Review added resources or prompts")

            async def invoke(name, request, error=None):
                response = await client.call_tool(name, request)
                calls[name] = calls.get(name, 0) + 1
                message = " ".join(getattr(c, "text", "") for c in response.content)
                if error:
                    require(response.isError and error in message, f"Expected {error}, got {message[:180]}")
                    rejections.append(error)
                    return
                require(not response.isError, message[:200])
                data = response.structuredContent
                require(isinstance(data, dict), "Structured result missing")
                return data

            evidence = {}
            blocked = {("2194", "1.3"), ("4163", "2.2"), ("4163", "1.3")}
            for key in models.KEYS:
                response = await invoke("city_model_compare", {"building": key})
                require(response == models.compare(key), "LoD comparison")
                for row in response["levels"]:
                    lod = row["lod"]
                    args = dict(building=key, lod=lod)
                    groups = await invoke("city_model_surfaces", args)
                    require(groups == models.surfaces(key, lod), "Source groups")
                    digest = None
                    if (key, lod) in blocked:
                        require(row["mesh"]["degenerate_triangles"] == 1 and row["mesh"]["volume_m3"] is None,
                                f"Inspect unexpected mesh result for {key}/{lod}: {row['mesh']}")
                        await invoke("city_model_obj", args, "Conversion blocked")
                    else:
                        result = await invoke("city_model_obj", args)
                        require(result == models.export(key, lod), "OBJ mismatch")
                        digest = sha256(result["obj"].encode()).hexdigest()
                        v, f = models.parse_obj(result["obj"], result["part_id"])
                        audit = await invoke("city_mesh_check", dict(vertices_mm=v, triangles=f))
                        require(audit == row["mesh"] and abs(row["difference_m3"]) < 0.15, "Volume check")
                    evidence[key + "/" + lod] = dict(obj_sha256=digest, volume_m3=row["mesh"]["volume_m3"],
                                                      roof=groups["groups"]["RoofSurface"])
            await invoke("city_model_obj", {"building": "../"}, "Choose 2194")
            await invoke("city_model_surfaces", {"lod": "3.0"}, "Choose LoD")
            await invoke("city_model_compare", {"building": 4167}, "valid string")
            v = [[0, 0, 0], [1000, 0, 0], [0, 1000, 0], [0, 0, 1000]]
            f = [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]]
            for bad, msg in [([[0, 1, 4]], "zero-based"), ([[0, 0, 1]], "Repeated"),
                             (f + f, "Duplicate triangle"), ([[True, 1, 2]], "valid integer")]:
                await invoke("city_mesh_check", dict(vertices_mm=v, triangles=bad), msg)
            for faces in [f, f[:3], [face[::-1] for face in f]]:
                response = await invoke("city_mesh_check", dict(vertices_mm=v, triangles=faces))
                require(response == check(v, faces), "Mesh check")
            require(await invoke("city_model_compare", {}) == models.compare("4167"), "Recovery")
            print(json.dumps(dict(
                python=platform.python_version(), mcp=version("mcp"), protocol=protocol,
                cjio=version("cjio"), numpy=version("numpy"), earcut=version("mapbox-earcut"),
                openblas_kernel=os.environ["OPENBLAS_CORETYPE"],
                calls=calls, expected_errors=rejections, recovered=True, snapshot=models.DIGEST,
                credit=models.CREDIT, conversions=evidence,
                scope="Three Delft buildings. Local protocol only. No agent or host trial."
            ), sort_keys=True, indent=2))
