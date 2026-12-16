"""Offline transfer tests. All city-specific expectations here belong to an invented graph."""
import asyncio
from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import __main__ as cli, checks, data, local_study
from .test_contracts import LocalPackage


class LocalTransfer(LocalPackage):
    link = [{"u": 2, "v": 3}]

    def command(self, *args):
        with patch("sys.argv", ["walking", *args, "--city", self.city]), redirect_stdout(io.StringIO()) as out:
            cli.main()
        return json.loads(out.getvalue())

    def test_cli_closure_distances_and_origin_sets(self):
        before = self.command("analyze-local", "--run-id", "baseline")
        after = self.command("analyze-local", "--run-id", "closure", "--close", "2", "3")
        result = self.command("compare-local", "--baseline-id", "baseline", "--scenario-id", "closure")
        self.assertEqual(before["suggested_closure"], {"u": 2, "v": 3, "baseline_routes_using_link": 2})
        self.assertEqual((before["within_threshold"], after["within_threshold"]), (3, 1))
        self.assertEqual(sorted(after["removed_directed_edges"]), [[2, 3, 0], [3, 2, 0]])
        self.assertEqual(result["crossed_threshold_origin_ids"], ["fixture/1", "fixture/2"])
        self.assertEqual(result["newly_unreachable_origin_ids"], [])
        self.assertEqual(result["scenario_routes_using_closed_link_origin_ids"], [])
        self.assertEqual(result["kind"], "synthetic")
        self.assertFalse(result["product_qualified"])
        tables = []
        for run, expected in (("baseline", [890, 445, 445]), ("closure", [1780, 1335, 445])):
            page = self.command("read-local", "--run-id", run, "--name", "accessibility.csv")
            rows = list(csv.DictReader(io.StringIO(page["text"])))
            self.assertEqual([float(r["network_m"]) for r in rows], expected)
            for row, length in zip(rows, expected, strict=True):
                self.assertAlmostEqual(float(row["total_m"]), length)
                self.assertAlmostEqual(float(row["estimated_minutes"]), length / 80)
                self.assertEqual(row["kind"], "synthetic")
                self.assertEqual(row["manifest_sha256"], before["manifest_sha256"])
            tables.append({row["origin_id"]: row for row in rows})
        routes = self.command("read-local", "--run-id", "baseline", "--name", "routes.geojson")
        paths = {p["origin_id"]: p["edges"] for p in
                 (feature["properties"] for feature in json.loads(routes["text"])["features"])}
        subject = checks.closure_diagnostic_origin(self.city, tables[0], paths, before["suggested_closure"])
        self.assertEqual(subject, "fixture/1")
        checks.check_closure_coverage(lambda label, passed: self.assertTrue(passed, label), *tables, result)
        report = self.command("read-local", "--run-id", "closure", "--name", "report.md")["text"]
        for phrase in ("synthetic", "MIT", "1200 m", "4.8 km/h", "unknown access", "2 ↔ 3"):
            self.assertIn(phrase, report)
        self.assertIn("3 of 3 → 1 of 3", report)
        self.assertIn("| fixture/1 | 890.00 | 1780.00 | 890.00 | fixture/3 ? | fixture/3 ? | within → outside |", report)
        self.assertIn("| Different library reached | 0 |", report)
        self.assertIn(before["manifest_sha256"], report)
        self.assertNotIn("ODbL", report)
        self.assertFalse((self.root / "inputs").exists())
        self.assertFalse((self.root / "results").exists())
        self.assertNotIn(self.city, data.status()["cities"])

    def test_disconnection_is_counted_on_the_changed_graph(self):
        local_study.analyze(self.city, "before")
        after = local_study.analyze(self.city, "after", [{"u": 1, "v": 2}])
        result = local_study.compare(self.city, "before", "after")
        self.assertEqual(after["quality"]["input_connected_school_objects"], 3)
        self.assertEqual(after["quality"]["connected_school_objects"], 2)
        self.assertEqual(result["newly_unreachable_origin_ids"], ["fixture/1"])
        self.assertEqual(result["crossed_threshold_origin_ids"], [])
        narrative = local_study.artifact(self.city, "after", "report.md")["text"]
        self.assertIn("| Unreachable on this network | 1 |", narrative)
        self.assertNotIn("1 are unreachable", narrative)
        self.assertIn("| fixture/1 | 890.00 | — | — | fixture/3 ? | — | within → unreachable |", narrative)
        self.assertIn("| Different library reached | 0 |", narrative)

    def test_settings_come_from_this_package_and_comparisons_cannot_mix_versions(self):
        local_study.analyze(self.city, "old")
        recipe = {**self.read("recipe.json"), "threshold_m": 500, "walking_speed_kph": 3.0,
                  "limits": ["Synthetic input only. " + "Long text. " * 2000]}
        data.dump(self.folder / "recipe.json", recipe)
        digest = data.sha(self.folder / "recipe.json")
        data.dump(self.folder / "case.lock.json", {**self.read("case.lock.json"), "recipe_sha256": digest})
        self.write_manifest({**self.read("manifest.json"), "recipe_sha256": digest})
        new = local_study.analyze(self.city, "new")
        self.assertEqual((new["threshold_m"], new["walking_speed_kph"], new["within_threshold"]), (500, 3, 2))
        self.assertIsNotNone(local_study.artifact(self.city, "new")["next_offset"])
        local_study.analyze(self.city, "changed", self.link)
        with self.assertRaisesRegex(ValueError, "identity"):
            local_study.compare(self.city, "old", "changed")
        self.assertEqual(local_study.compare(self.city, "new", "changed")["within_before"], 2)

    def test_input_and_output_tampering_recovery(self):
        path = self.folder / "network.graphml"
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        with self.assertRaisesRegex(ValueError, "identity"):
            local_study.analyze(self.city, "base")
        self.assertFalse((self.root / "local-results").exists())
        path.write_bytes(original)
        local_study.analyze(self.city, "base")
        local_study.analyze(self.city, "closed", self.link)
        run = self.root / "local-results" / self.city / "base"
        for file in ("routes.geojson", "accessibility.csv", "report.md"):
            path = run / file
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.subTest(file=file), self.assertRaisesRegex(ValueError, "artifact differs"):
                local_study.compare(self.city, "base", "closed")
            path.write_bytes(original)
        self.assertEqual(local_study.compare(self.city, "base", "closed")["within_after"], 1)
        summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
        summary["source"]["license"] = "other"
        data.dump(run / "summary.json", summary)
        with self.assertRaisesRegex(ValueError, "identity"):
            local_study.artifact(self.city, "base")

    def test_output_paths_and_modes_are_bounded(self):
        for args in (("analyze-local", "--run-id", "one", "--mode", "live"),
                     ("analyze-local", "--run-id", "../outside"), ("analyze-local", "--close", "1"),
                     ("compare-local", "--baseline-id", "one"), ("serve-study",)):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.command(*args)
        with self.assertRaises(ValueError):
            local_study.analyze("helsinki", "test")
        with self.assertRaises(ValueError):
            local_study.artifact(self.city, "run", "../recipe.json")
        with self.assertRaises(ValueError):
            local_study.analyze(self.city, "bad", [{"u": True, "v": 2}])
        (self.root / "local-results").symlink_to(self.folder, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "workspace"):
            local_study.analyze(self.city, "run")
        self.assertFalse((self.folder / self.city).exists())

    def test_empty_stdio_workspace_rejects_recovers_and_matches_every_native_page(self):
        remote = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cache = self.enterContext(tempfile.TemporaryDirectory())
        params = StdioServerParameters(command=sys.executable, args=["-B", "-m", "urban_mcp_walking", "serve-study"],
                                       cwd=Path(__file__).resolve().parents[1],
                                       env={"URBAN_MCP_DATA": str(remote), "MPLCONFIGDIR": cache})
        self.assertFalse(list(remote.iterdir()))

        async def exercise(client):
            await client.initialize()
            tools = {t.name: t.annotations for t in (await client.list_tools()).tools}
            self.assertEqual(set(tools), {"walking_local_" + suffix for suffix in
                                         ("preflight", "accessibility", "compare", "read_artifact")})
            self.assertTrue(all(not t.openWorldHint for t in tools.values()))
            self.assertEqual([name for name, t in tools.items() if not t.readOnlyHint], ["walking_local_accessibility"])
            self.assertFalse((await client.list_resources()).resources)
            self.assertFalse((await client.list_resource_templates()).resourceTemplates)
            self.assertFalse((await client.list_prompts()).prompts)

            async def invoke(tool, reject=False, **args):
                response = await client.call_tool("walking_local_" + tool, {"city": self.city, **args})
                self.assertEqual(response.isError, reject, response.content)
                if not reject:
                    return checks.payload(response)

            self.assertFalse((await invoke("preflight"))["input_checks_passed"])
            await invoke("accessibility", reject=True, run_id="base")
            self.assertFalse(list(remote.iterdir()))
            shutil.copytree(self.folder, remote / "local-case")
            self.assertTrue((await invoke("preflight"))["input_checks_passed"])
            await invoke("accessibility", reject=True, run_id="closed", closures=[{"u": 3, "v": 99}])
            for run, links in (("base", []), ("closed", self.link)):
                native = local_study.analyze(self.city, run, links)
                self.assertEqual(await invoke("accessibility", run_id=run, closures=links), native)
                await invoke("accessibility", reject=True, run_id=run)
                for name in native["artifacts"]:
                    cursor, chunks = 0, []
                    while cursor is not None:
                        page = await invoke("read_artifact", run_id=run, name=name, offset=cursor, limit=701)
                        self.assertEqual(page, local_study.artifact(self.city, run, name, cursor, 701))
                        chunks.append(page["text"])
                        cursor = page["next_offset"]
                    path = self.root / "local-results" / self.city / run / name
                    self.assertEqual("".join(chunks).encode(), path.read_bytes())
                    self.assertEqual(page["sha256"], data.sha(path))
            await invoke("read_artifact", reject=True, run_id="base", name="../recipe.json")
            await invoke("compare", reject=True, baseline_id="closed", scenario_id="base")
            self.assertEqual(await invoke("compare", baseline_id="base", scenario_id="closed"),
                             local_study.compare(self.city, "base", "closed"))

        async def run():
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await exercise(client)
        asyncio.run(run())
