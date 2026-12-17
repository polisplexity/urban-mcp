"""Exercise the real stdio interface in an isolated process without a model."""
from importlib.metadata import version
import json
import platform
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from io import StringIO
from itertools import permutations

import ezdxf

from . import plans


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


async def run():
    args = ["-m", "urban_mcp_bim", "serve"]
    params = StdioServerParameters(command=sys.executable, args=args)
    calls = {}
    rejections = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            protocol = (await client.initialize()).protocolVersion
            tools = (await client.list_tools()).tools
            names = {"bim_slab_inventory", "bim_slab_plan", "bim_level_overlap", "bim_plan_dxf"}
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

            def readback(result, parts):
                def area(points):
                    pairs = zip(points, points[1:] + points[:1])
                    return abs(sum(x * v - y * u for (x, y), (u, v) in pairs)) / 2e6

                doc = ezdxf.read(StringIO(result["dxf"]))
                require(doc.units == ezdxf.units.MM and doc.dxfversion == "AC1024", "Drawing units")
                expected = []
                measured = 0
                for i, part in enumerate(parts):
                    expected.append((i, "OUTLINE", part["outer_mm"]))
                    expected.extend((i, "VOID", h) for h in part["holes_mm"])
                for entity, (i, layer, points) in zip(doc.modelspace(), expected, strict=True):
                    require(entity.closed and entity.dxf.layer == layer, "Layer or closure")
                    require([list(p) for p in entity.get_points("xy")] == points, "DXF coordinates")
                    measured += area(points) * (1 if layer == "OUTLINE" else -1)
                    tags = [tag.value for tag in entity.get_xdata("URBAN_MCP")]
                    require(tags[-1] == i and tags[0] == result["credit"], "Drawing metadata")
                    if result["global_id"]:
                        require(tags[1] == result["global_id"] and tags[2] == plans.SOURCE, "IFC identity")
                require(abs(measured - result["area_m2"]) < 0.000006, "Independent ring area")
                return len(expected)

            inventory = await invoke("bim_slab_inventory", {})
            require(inventory == plans.inventory(), "Inventory mismatch")
            levels = sorted({row["storey_mm"] for row in inventory["slabs"]})
            require(len(levels) == 6, "Storey count")
            total = 0
            for row in inventory["slabs"]:
                key = row["global_id"]
                data = await invoke("bim_slab_plan", dict(global_id=key))
                require(data == plans.slab_plan(key), "Projected rings")
                require(abs(data["difference_m2"]) < 0.024, "Review the precision grid")
                drawing = await invoke("bim_plan_dxf", dict(global_id=key))
                require(drawing["area_m2"] == row["area_m2"], "Drawing area")
                total += readback(drawing, data["parts"])
            require(total == 107, "Expected 17 outlines plus 90 holes")
            for a, b in permutations(levels, 2):
                pair = await invoke("bim_level_overlap", dict(left_mm=a, right_mm=b))
                require(pair == plans.overlap(a, b), "Storey overlay")
                for side in ("left", "right"):
                    diff = pair["common_m2"] + pair[side + "_only_m2"] - pair[side]["union_m2"]
                    require(abs(diff) <= 0.000011, "Area partition")
            square = [[0, 0], [5000, 0], [5000, 4000], [0, 4000]]
            hole = [[1000, 1000], [1000, 2000], [2000, 2000], [2000, 1000]]
            own = dict(outer_mm=square, holes_mm=[hole])
            cad = "bim_plan_dxf"
            custom = await invoke(cad, own)
            require(custom["area_m2"] == 19 and readback(custom, [own]) == 2, "Custom polygon")
            await invoke("bim_slab_plan", dict(global_id="unknown"), "Choose a GlobalId")
            await invoke("bim_level_overlap", dict(left_mm=3350), "different storeys")
            await invoke("bim_level_overlap", dict(right_mm=1), "Unknown storey")
            await invoke("bim_level_overlap", dict(right_mm=True), "valid integer")
            await invoke(cad, {}, "Provide a slab")
            await invoke(cad, dict(own, global_id=key), "either a slab")
            await invoke(cad, dict(outer_mm=square + [square[0]]), "unique vertices")
            await invoke(cad, dict(outer_mm=hole, holes_mm=[square]), "hole placement")
            await invoke(cad, dict(outer_mm=square * 65), "outer ring")
            await invoke(cad, dict(outer_mm=[[0, 0], [0, 1], [1.5, 0]]), "valid integer")
            pair = await invoke("bim_level_overlap", {})
            require(pair == plans.overlap(0, 3350) and pair["common_m2"] == 887.49546, "Recovery")
            print(json.dumps(dict(
                python=platform.python_version(), mcp=version("mcp"), protocol=protocol,
                ifcopenshell=version("ifcopenshell"), ezdxf=version("ezdxf"), shapely=version("shapely"),
                calls=calls, expected_errors=rejections, recovered=True, snapshot=plans.DIGEST,
                default_pair=pair, storeys_mm=levels, slabs=len(inventory["slabs"]), dxf_rings=total,
                scope="Esplan derivative and synthetic checks. Local stdio only. No host trial."
            ), sort_keys=True, indent=2))
